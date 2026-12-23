"""Finds the person a run is about. Runs name them in several ways, depending on the workflow."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.db import models as m


def _uuid(text: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def person_of(session: Session, run: m.WorkflowRun) -> m.Person | None:
    """The person behind a run, or None for a run about no one, such as a retention sweep."""
    ref, row_id = run.subject_id, _uuid(run.subject_id)
    person_id: uuid.UUID | None = None
    if run.subject_type == "employee":
        # An employee id, an employee code, or the candidate reference onboarding starts with.
        person_id = (
            session.scalar(select(m.Employee.person_id).where(m.Employee.id == row_id))
            if row_id
            else session.scalar(select(m.Employee.person_id).where(m.Employee.employee_code == ref))
            or session.scalar(select(m.Candidate.person_id).where(m.Candidate.external_ref == ref))
        )
    elif run.subject_type == "applicant":
        person_id = session.scalar(select(m.Application.person_id).where(m.Application.ref == ref))
    elif run.subject_type == "person":
        person_id = row_id
    return session.get(m.Person, person_id) if person_id else None
