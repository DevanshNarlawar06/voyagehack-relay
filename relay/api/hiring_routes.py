"""New hires: HR drafts an offer, its approver decides it, then HR starts onboarding (PRD 5.1).

Approving an offer is a reserved decision. Drafting one only opens that decision as a task, and
the engine checks the recorded approval again before it starts a run, so no route here can skip it.
"""

from __future__ import annotations

import secrets
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import Auth, Db, Services
from relay.api.talent_routes import chosen_application, record_offer
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.engine.engine import TriggerRefused
from relay.db import models as m

router = APIRouter(prefix="/api/v1", tags=["hiring"])

OFFER_EVENT = "candidate.offer_accepted"
APPROVE_OFFER = "hiring.offer.approve"
_STARTED = "onboarding_started"
_ACCEPTED = "offer_accepted"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
OfferStatus = Literal["awaiting_approval", "approved", "rejected", "not_approved"]


class HireIn(BaseModel):
    """A new hire and the offer they accepted, for approval."""

    full_name: Text
    personal_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    role_title: Text
    grade: str = Field(pattern=r"^G[1-9]$")
    manager_code: str = Field(min_length=1, max_length=32)
    joining_date: date
    annual_ctc_inr: int = Field(gt=0, le=1_000_000_000)
    application_ref: str | None = Field(default=None, max_length=32)  # chosen through hiring


class HireOut(BaseModel):
    """One new hire: where the offer stands, and the onboarding run once it has started."""

    candidate_ref: str
    full_name: str
    role_title: str | None
    department: str | None
    grade: str
    joining_date: date
    offer_status: OfferStatus
    annual_ctc_inr: int | None = None  # only for people who may approve offers
    run_id: UUID | None = None


class ManagerOut(BaseModel):
    """Someone a new hire can report to."""

    employee_code: str
    full_name: str
    department: str | None
    location: str | None


class StartedOut(BaseModel):
    """The onboarding run that was started."""

    run_id: UUID


def managers_of(session: Session) -> list[ManagerOut]:
    rows = session.execute(
        select(m.Employee, m.Person.full_name, m.User.roles)
        .join(m.Person, m.Person.id == m.Employee.person_id)
        .join(m.User, m.User.person_id == m.Employee.person_id)
        .where(m.Employee.state == m.EmployeeState.ACTIVE, m.Employee.employee_code.is_not(None))
        .order_by(m.Employee.employee_code)
    ).all()
    return [
        ManagerOut(
            employee_code=str(employee.employee_code),
            full_name=name,
            department=employee.department,
            location=employee.location,
        )
        for employee, name, roles in rows
        if "manager" in roles
    ]


def _offer_tasks(session: Session) -> dict[str, m.HumanTask]:
    """The latest offer decision per candidate."""
    tasks = session.scalars(
        select(m.HumanTask)
        .where(m.HumanTask.action == APPROVE_OFFER)
        .order_by(m.HumanTask.created_at)
    )
    return {str((task.context_packet or {}).get("candidate_ref")): task for task in tasks}


def _runs(session: Session) -> dict[str, UUID]:
    """The onboarding run per candidate."""
    runs = session.scalars(
        select(m.WorkflowRun)
        .where(m.WorkflowRun.definition_name == "onboarding")
        .order_by(m.WorkflowRun.started_at)
    )
    return {str((run.context.get("trigger") or {}).get("candidate_ref")): run.id for run in runs}


def _offer_status(task: m.HumanTask | None) -> OfferStatus:
    if task is None:
        return "not_approved"
    if task.status is not m.HumanTaskStatus.DECIDED:
        return "awaiting_approval"
    return "approved" if (task.decision or {}).get("option") == "approve" else "rejected"


def draft_offer(
    session: Session,
    person: m.Person,
    *,
    role_title: str,
    grade: str,
    manager: ManagerOut,
    joining_date: date,
    annual_ctc_inr: int,
) -> tuple[m.Candidate, m.Offer]:
    """Store an offer and open its decision for the approver. It approves nothing."""
    ref = f"HIRE-{secrets.token_hex(4).upper()}"
    candidate = m.Candidate(person_id=person.id, status=_ACCEPTED, external_ref=ref)
    session.add(candidate)
    session.flush()
    offer = m.Offer(
        candidate_id=candidate.id,
        ctc={"annual_inr": annual_ctc_inr},
        grade=grade,
        role_title=role_title,
        department=manager.department,
        location=manager.location,
        joining_date=joining_date,
    )
    session.add(offer)
    session.flush()
    candidate.offer_id = offer.id
    session.add(
        m.HumanTask(
            kind=m.HumanTaskKind.RESERVED_DECISION,
            action=APPROVE_OFFER,
            assignee_role="approver_offer",
            options=["approve", "reject"],
            context_packet={
                "candidate_ref": ref,
                "manager_code": manager.employee_code,
                "title": f"Approve the offer for {person.full_name}",
                "summary": f"{role_title}, reporting to {manager.full_name}. "
                "The pay is encrypted, so it is shown on the New hires page and not here.",
                "facts": {
                    "Grade": grade,
                    "Department": manager.department or "Not set",
                    "Joining date": joining_date.isoformat(),
                },
            },
        )
    )
    return candidate, offer


@router.get("/hires")
def list_hires(auth: Auth, session: Db) -> list[HireOut]:
    """New hires, newest first. Pay is shown only to people who may approve offers."""
    approver = auth.check(APPROVE_OFFER).effect == "ALLOW"
    if not approver:
        auth.require("employee.read")
    tasks, runs = _offer_tasks(session), _runs(session)
    rows = session.execute(
        select(m.Candidate, m.Offer, m.Person.full_name)
        .join(m.Offer, m.Offer.id == m.Candidate.offer_id)
        .join(m.Person, m.Person.id == m.Candidate.person_id)
        .order_by(m.Candidate.created_at.desc(), m.Candidate.external_ref)
    ).all()
    return [
        HireOut(
            candidate_ref=str(candidate.external_ref),
            full_name=name,
            role_title=offer.role_title,
            department=offer.department,
            grade=offer.grade,
            joining_date=offer.joining_date,
            offer_status=_offer_status(tasks.get(str(candidate.external_ref))),
            annual_ctc_inr=int(offer.ctc["annual_inr"]) if approver else None,
            run_id=runs.get(str(candidate.external_ref)),
        )
        for candidate, offer, name in rows
    ]


@router.get("/hires/managers")
def list_managers(auth: Auth, session: Db) -> list[ManagerOut]:
    """People a new hire can report to."""
    auth.require("employee.create")
    return managers_of(session)


@router.post("/hires", status_code=status.HTTP_201_CREATED)
def create_hire(body: HireIn, auth: Auth, session: Db, services: Services) -> HireOut:
    """Record a new hire and open the offer decision for its approver."""
    auth.require("employee.create")
    if body.joining_date < services.clock().date():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The joining date has already passed."
        )
    manager = next((x for x in managers_of(session) if x.employee_code == body.manager_code), None)
    if manager is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please choose a manager.")

    application = run = person = None
    if body.application_ref:
        application, run = chosen_application(session, body.application_ref)
        person = session.get(m.Person, application.person_id)
    if person is None:
        person = m.Person(full_name=body.full_name, email=body.personal_email)
        session.add(person)
        session.flush()
    candidate, offer = draft_offer(
        session,
        person,
        role_title=body.role_title,
        grade=body.grade,
        manager=manager,
        joining_date=body.joining_date,
        annual_ctc_inr=body.annual_ctc_inr,
    )
    ref = str(candidate.external_ref)
    if application is not None:
        application.hire_ref = ref
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action="hiring.offer.draft",
            subject_type="candidate",
            subject_id=ref,
            data={"grade": body.grade, "manager_code": body.manager_code},
        ),
    )
    session.commit()
    if run is not None:
        record_offer(services, run.id, ref, f"human:{auth.user.email}")
    return HireOut(
        candidate_ref=ref,
        full_name=person.full_name,
        role_title=offer.role_title,
        department=offer.department,
        grade=offer.grade,
        joining_date=offer.joining_date,
        offer_status="awaiting_approval",
    )


def _department_head(session: Session, department: str | None) -> str | None:
    """Imported candidates carry no manager, so they report to the head of the department."""
    return session.scalar(
        select(m.Employee.employee_code).where(
            m.Employee.department == department,
            m.Employee.manager_id.is_(None),
            m.Employee.state == m.EmployeeState.ACTIVE,
            m.Employee.employee_code.is_not(None),
        )
    )


@router.post("/hires/{candidate_ref}/onboarding", status_code=status.HTTP_201_CREATED)
def start_onboarding(candidate_ref: str, auth: Auth, session: Db, services: Services) -> StartedOut:
    """Start onboarding for a hire whose offer was approved. Starting twice is refused."""
    auth.require("events.ingest")
    if services.engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Workflows are not running.")
    # The row lock and the status make two clicks at once start one run.
    candidate = session.scalar(
        select(m.Candidate).where(m.Candidate.external_ref == candidate_ref).with_for_update()
    )
    offer = session.get(m.Offer, candidate.offer_id) if candidate and candidate.offer_id else None
    if candidate is None or offer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This new hire was not found.")
    if candidate.status == _STARTED or candidate_ref in _runs(session):
        raise HTTPException(status.HTTP_409_CONFLICT, "Onboarding has already started.")
    task = _offer_tasks(session).get(candidate_ref)
    if task is None or _offer_status(task) != "approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "The offer has not been approved yet.")
    person = session.get(m.Person, candidate.person_id)
    packet = task.context_packet or {}
    payload: dict[str, Any] = {
        "candidate_ref": candidate_ref,
        "manager_code": packet.get("manager_code") or _department_head(session, offer.department),
        "decision_task_id": str(task.id),
        "subject_label": person.full_name if person else candidate_ref,
    }
    offer.approved_decision_id = task.id
    candidate.status = _STARTED
    session.commit()  # the engine works in its own transaction
    run_ids: list[UUID] = []
    try:
        run_ids = list(
            services.engine.handle_event(
                OFFER_EVENT,
                payload,
                actor=f"human:{auth.user.email}",
                subject_id=candidate_ref,
            )
        )
    except TriggerRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    finally:
        if not run_ids:  # nothing started, so let HR try again
            candidate.status = _ACCEPTED
            session.commit()
    if not run_ids:
        raise HTTPException(status.HTTP_409_CONFLICT, "No onboarding workflow is active.")
    return StartedOut(run_id=run_ids[0])
