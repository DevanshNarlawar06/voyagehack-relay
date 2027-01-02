"""Save a checked import. Everything here happens in the caller's transaction."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relay.data_import.plan import Plan
from relay.db import models as m

RECORDED_BY = "import"
_LOCK = 7_401_923  # one import at a time, so two cannot add the same person


def lock_imports(session: Session) -> None:
    """Wait for any other import to finish. Released when the transaction ends."""
    session.execute(select(func.pg_advisory_xact_lock(_LOCK)))


def save_people(session: Session, plan: Plan, *, today: date) -> None:
    """Add employees, their managers, sign-ins and opening leave balances."""
    added: dict[str, m.Employee] = {}
    for row in plan.employees:
        person = m.Person(**row.person)
        session.add(person)
        session.flush()
        employee = m.Employee(person_id=person.id, employee_code=row.code, **row.work)
        session.add(employee)
        added[row.code] = employee
    session.flush()

    ids: dict[str, UUID] = {
        code: employee_id
        for code, employee_id in session.execute(select(m.Employee.employee_code, m.Employee.id))
        if code
    }
    for row in plan.employees:
        if row.manager_code:
            added[row.code].manager_id = ids[row.manager_code]
        session.add(
            m.LifecycleEvent(
                employee_id=added[row.code].id,
                event_type="imported",
                payload={"state": added[row.code].state.value},
            )
        )
    names = {row.code: row.person for row in plan.employees}
    for code in plan.sign_ins:
        session.add(
            m.User(
                email=names[code]["email"],
                display_name=names[code]["full_name"],
                roles=["manager", "employee"],
                person_id=added[code].person_id,
            )
        )
    for code, days in plan.leave.items():
        for kind, amount in days.items():
            session.add(
                m.LeaveEntry(
                    employee_id=ids[code],
                    entry=m.LeaveEntryKind.OPENING,
                    leave_type=m.LeaveType(kind),
                    days=amount,
                    start_date=today,
                    end_date=today,
                    recorded_by=RECORDED_BY,
                )
            )
    session.flush()
