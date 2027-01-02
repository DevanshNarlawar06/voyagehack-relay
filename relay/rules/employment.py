"""Finding the right employment. A person can have several: a rehire gets a record of their own."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, case, select
from sqlalchemy.orm import Session

from relay.db import models as m


def _newest_first(person_id: uuid.UUID) -> Select[m.Employee]:
    """A person's employments: a current one before an ended one, then the newest."""
    ended = case((m.Employee.state == m.EmployeeState.EXITED, 1), else_=0)
    return (
        select(m.Employee)
        .where(m.Employee.person_id == person_id)
        .order_by(ended, m.Employee.created_at.desc(), m.Employee.id)
    )


def current_employment(session: Session, person_id: uuid.UUID) -> m.Employee | None:
    """The employment to act on for a person: the open one, or else the last one they had."""
    found: m.Employee | None = session.scalar(_newest_first(person_id).limit(1))
    return found
