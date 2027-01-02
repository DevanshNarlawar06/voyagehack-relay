"""What a new joiner sees: where their onboarding is, and the one thing to do next."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.db import models as m

Status = Literal["done", "now", "later"]
Task = Literal["documents", "policies"]
_DONE = {m.StepStatus.SUCCEEDED, m.StepStatus.SKIPPED}

# The stages in a joiner's words, and the workflow step that ends each one.
_STAGES: tuple[tuple[str, str], ...] = (
    ("Send your documents", "await_documents"),
    ("We check your documents", "activate_employee_id"),
    ("We set up your laptop, accounts and pay", "schedule_day_one"),
    ("Read the company policies", "policy_acknowledgements"),
    ("Ready for day one", "readiness_gate"),
)
_ASKS: dict[str, Task] = {"await_documents": "documents", "policy_acknowledgements": "policies"}


@dataclass(frozen=True)
class Stage:
    """One line on the joiner's page."""

    label: str
    status: Status


@dataclass(frozen=True)
class Onboarding:
    """A joiner's own onboarding."""

    run_id: UUID
    role_title: str | None
    department: str | None
    joining_date: date | None
    stages: list[Stage]
    todo: Task | None
    employee_code: str | None


def onboarding_of(session: Session, person_id: UUID) -> Onboarding | None:
    """The joiner's latest onboarding, or None when it has not started."""
    candidate = session.scalar(
        select(m.Candidate)
        .where(m.Candidate.person_id == person_id)
        .order_by(m.Candidate.created_at.desc())
        .limit(1)
    )
    if candidate is None:
        return None
    run = session.scalar(
        select(m.WorkflowRun)
        .where(
            m.WorkflowRun.definition_name == "onboarding",
            m.WorkflowRun.context["trigger"]["candidate_ref"].astext == candidate.external_ref,
        )
        .order_by(m.WorkflowRun.started_at.desc())
        .limit(1)
    )
    if run is None:
        return None
    offer = session.get(m.Offer, candidate.offer_id) if candidate.offer_id else None
    steps = {
        step.step_id: step.status
        for step in session.scalars(select(m.StepRun).where(m.StepRun.run_id == run.id))
    }
    stages: list[Stage] = []
    for label, step_id in _STAGES:
        if step_id not in steps:  # HR took this step out of the workflow
            continue
        done = steps[step_id] in _DONE
        current = not done and all(stage.status == "done" for stage in stages)
        stages.append(Stage(label, "done" if done else "now" if current else "later"))
    employee = session.scalar(
        select(m.Employee.employee_code).where(m.Employee.person_id == person_id)
    )
    waiting = (
        task for step_id, task in _ASKS.items() if steps.get(step_id) is m.StepStatus.WAITING_TIMER
    )
    return Onboarding(
        run_id=run.id,
        role_title=offer.role_title if offer else None,
        department=offer.department if offer else None,
        joining_date=offer.joining_date if offer else None,
        stages=stages,
        todo=next(waiting, None),
        employee_code=employee,
    )
