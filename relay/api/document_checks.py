"""Where each joiner document stands, read from what the onboarding run already recorded.

Nothing here is stored. A document is verified when the workflow dated it or its identity check
passed, and needs a look when that check stopped for a person.
"""

from __future__ import annotations

import enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.db import models as m
from relay.rules.retention import PURGED

ONBOARDING = "onboarding"
# What the invitation asks for (rules.hr.issue_upload_link).
ASKED_FOR = (
    m.DocumentCategory.PAN,
    m.DocumentCategory.AADHAAR,
    m.DocumentCategory.BANK_PROOF,
)
IDENTITY_CHECK = "cross_check"
_CHECKING = ("collect_documents", "extract_documents", IDENTITY_CHECK)
_STOPPED = {m.StepStatus.WAITING_HUMAN, m.StepStatus.PARKED, m.StepStatus.FAILED}
_ENDED = {m.RunStatus.CANCELLED, m.RunStatus.FAILED, m.RunStatus.COMPLETED}


class DocumentStatus(enum.StrEnum):
    """What HR is told about one document."""

    VERIFIED = "verified"
    BEING_CHECKED = "being_checked"
    NEEDS_A_LOOK = "needs_a_look"
    NOT_RECEIVED = "not_received"


class DocumentCheck(BaseModel):
    """One row of the checklist. `id` is empty when nothing was received."""

    id: UUID | None
    category: str
    status: DocumentStatus
    can_open: bool  # false when nothing was received, or the file was deleted under retention


def onboarding_run(session: Session, employee_id: UUID) -> m.WorkflowRun | None:
    """The employee's latest onboarding run that was not cancelled."""
    return session.scalar(
        select(m.WorkflowRun)
        .where(
            m.WorkflowRun.definition_name == ONBOARDING,
            m.WorkflowRun.status != m.RunStatus.CANCELLED,
            m.WorkflowRun.context["ctx"]["employee"]["employee_id"].astext == str(employee_id),
        )
        .order_by(m.WorkflowRun.started_at.desc())
        .limit(1)
    )


def person_of_run(session: Session, run: m.WorkflowRun) -> UUID | None:
    """The joiner an onboarding run is about, or None before their record exists."""
    employee_id = (_ctx(run).get("employee") or {}).get("employee_id")
    if run.definition_name != ONBOARDING or not employee_id:
        return None
    return session.scalar(select(m.Employee.person_id).where(m.Employee.id == UUID(employee_id)))


def checklist(session: Session, person_id: UUID, run: m.WorkflowRun | None) -> list[DocumentCheck]:
    """Every document the person uploaded, then those asked for that never came.

    An upload the run never took in is left out once a later file of the same kind replaced it.
    """
    # Named columns only, so the encrypted contents are never opened here.
    rows = session.execute(
        select(m.Document.id, m.Document.category, m.Document.storage_ref, m.Document.validation)
        .where(m.Document.person_id == person_id)
        .order_by(m.Document.created_at, m.Document.category)
    ).all()
    taken = _taken_in(run)
    replaced = {row.category for row in rows if str(row.id) in taken}
    steps = _steps(session, run)
    flagged = _flagged(steps, {row.category for row in rows if str(row.id) in taken})
    checks = []
    for row in rows:
        in_run = str(row.id) in taken
        if (row.validation or {}).get("verified_at"):
            status = DocumentStatus.VERIFIED
        elif in_run:
            status = _in_run(run, steps, row.category, flagged)
        elif row.category in replaced:
            continue
        else:
            status = DocumentStatus.NEEDS_A_LOOK  # no run is checking it
        checks.append(
            DocumentCheck(
                id=row.id,
                category=row.category.value,
                status=status,
                can_open=row.storage_ref != PURGED,
            )
        )
    received = {row.category for row in rows}
    if run is not None:
        checks += [
            DocumentCheck(
                id=None, category=c.value, status=DocumentStatus.NOT_RECEIVED, can_open=False
            )
            for c in ASKED_FOR
            if c not in received
        ]
    return checks


def _ctx(run: m.WorkflowRun | None) -> dict[str, Any]:
    return dict(((run.context if run else None) or {}).get("ctx") or {})


def _taken_in(run: m.WorkflowRun | None) -> set[str]:
    """Ids of the documents the run is checking."""
    documents = (_ctx(run).get("upload") or {}).get("documents")
    return {str(d["id"]) for d in documents} if isinstance(documents, list) else set()


def _steps(session: Session, run: m.WorkflowRun | None) -> dict[str, m.StepRun]:
    if run is None:
        return {}
    query = select(m.StepRun).where(m.StepRun.run_id == run.id, m.StepRun.step_id.in_(_CHECKING))
    return {step.step_id: step for step in session.scalars(query)}


def _state(step: m.StepRun) -> m.StepStatus:
    """A paused step still stands where it was paused."""
    return step.paused_from or step.status if step.status is m.StepStatus.PAUSED else step.status


def _flagged(
    steps: dict[str, m.StepRun], uploaded: set[m.DocumentCategory]
) -> set[m.DocumentCategory]:
    """The kinds of document a person has to look at: those in conflict, or all when none is named."""
    stopped = [step for step in steps.values() if _state(step) in _STOPPED]
    if not stopped:
        return set()
    named: set[m.DocumentCategory] = set()
    for field in (f for step in stopped for f in (step.error or {}).get("fields") or []):
        if field == "dob":
            named |= {m.DocumentCategory.PAN, m.DocumentCategory.AADHAAR}
        elif field == "joining_date":  # stated on the signed acceptance form
            named.add(m.DocumentCategory.OTHER)
        else:
            named |= {c for c in uploaded if c.value == str(field).split(".")[0]}
    return named & uploaded or uploaded


def _in_run(
    run: m.WorkflowRun | None,
    steps: dict[str, m.StepRun],
    category: m.DocumentCategory,
    flagged: set[m.DocumentCategory],
) -> DocumentStatus:
    check = steps.get(IDENTITY_CHECK)
    if check is not None and check.status is m.StepStatus.SUCCEEDED:
        return DocumentStatus.VERIFIED
    if category in flagged or (run is not None and run.status in _ENDED):
        return DocumentStatus.NEEDS_A_LOOK
    return DocumentStatus.BEING_CHECKED
