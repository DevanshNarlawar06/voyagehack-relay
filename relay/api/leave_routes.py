"""Leave: HR records opening balances and leave taken; balances are worked out by rules (PRD 12.5)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import ApiServices, Auth, Authorizer, Db, Services
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.policy import SubjectRef
from relay.db import models as m
from relay.rules.leave import (
    Opening,
    Taken,
    balances_on,
    overdrawn,
    read_record,
    tracks_balances,
    working_days,
)

router = APIRouter(prefix="/api/v1", tags=["leave"])

READ, RECORD = "hr.leave.read", "hr.leave.record"

HalfDays = Annotated[Decimal, Field(ge=0, le=365, multiple_of=Decimal("0.5"))]


class OpeningIn(BaseModel):
    """The days someone had left at the end of `as_of`, from the system used before."""

    as_of: date
    earned: HalfDays
    casual: HalfDays
    sick: HalfDays


class LeaveIn(BaseModel):
    """Leave taken or booked. Weekends inside the dates are not counted."""

    leave_type: m.LeaveType
    start_date: date
    end_date: date
    half_day: bool = False
    manager_approved: bool = False


class BalanceOut(BaseModel):
    """One leave type: days left today, and days already booked for later."""

    leave_type: m.LeaveType
    left: float
    booked: float


class LeaveEntryOut(BaseModel):
    """One opening balance or one stretch of leave."""

    id: UUID
    entry: m.LeaveEntryKind
    leave_type: m.LeaveType
    days: float
    start_date: date
    end_date: date
    cancelled: bool


class LeaveOut(BaseModel):
    """An employee's leave. `balances` is empty when `known` is false: nothing is guessed."""

    known: bool
    as_of: date
    balances: list[BalanceOut]
    entries: list[LeaveEntryOut]
    source: str | None


def _refuse(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _tables(session: Session, services: ApiServices) -> dict[str, Any]:
    return dict(services.policy.policies(session).labour_rules.tables)


def _holidays(tables: dict[str, Any]) -> list[date]:
    return [date.fromisoformat(d) for d in tables.get("holidays", {}).get("dates", [])]


def _employee(session: Session, employee_id: UUID, *, lock: bool = False) -> m.Employee:
    query = select(m.Employee).where(m.Employee.id == employee_id)
    employee = session.scalar(query.with_for_update() if lock else query)
    if employee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This employee was not found.")
    return employee


def _to_change(
    auth: Authorizer, session: Session, services: ApiServices, employee_id: UUID
) -> tuple[m.Employee, dict[str, Any]]:
    """Check the caller may record this person's leave, and lock the record against a second click."""
    auth.require(RECORD, subject=SubjectRef(type="employee", id=str(employee_id)))
    employee = _employee(session, employee_id, lock=True)
    if auth.user.person_id is not None and auth.user.person_id == employee.person_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Someone else in HR has to record your own leave."
        )
    if employee.state is m.EmployeeState.EXITED:
        raise _refuse("This person has left, so their leave can no longer be changed.")
    if employee.joining_date is None:
        raise _refuse("This person has no joining date yet.")
    tables = _tables(session, services)
    if not tracks_balances(tables):
        raise _refuse("The active labour rules do not cover leave balances. Activate version 3.")
    return employee, tables


def _audit(
    session: Session, auth: Authorizer, action: str, employee: m.Employee, data: dict[str, Any]
) -> None:
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action=action,
            subject_type="employee",
            subject_id=str(employee.id),
            data=data,
        ),
    )


def _leave_out(session: Session, services: ApiServices, employee: m.Employee) -> LeaveOut:
    tables, today = _tables(session, services), services.clock().date()
    record = read_record(session, employee)
    known = record.known and tracks_balances(tables)
    balances = []
    if known:
        day = min(today, employee.last_working_day or today)
        for kind, left in balances_on(day, record, tables).items():
            booked = sum(t.days for t in record.taken if t.leave_type == kind and t.start > day)
            balances.append(
                BalanceOut(leave_type=m.LeaveType(kind), left=float(left), booked=float(booked))
            )
    rows = session.scalars(
        select(m.LeaveEntry)
        .where(m.LeaveEntry.employee_id == employee.id)
        .order_by(m.LeaveEntry.start_date.desc(), m.LeaveEntry.leave_type)
    )
    return LeaveOut(
        known=known,
        as_of=today,
        balances=balances,
        entries=[
            LeaveEntryOut(
                id=row.id,
                entry=row.entry,
                leave_type=row.leave_type,
                days=float(row.days),
                start_date=row.start_date,
                end_date=row.end_date,
                cancelled=row.cancelled_at is not None,
            )
            for row in rows
        ],
        source=tables["leave"]["balances"]["source"] if tracks_balances(tables) else None,
    )


@router.get("/employees/{employee_id}/leave")
def get_leave(employee_id: UUID, auth: Auth, session: Db, services: Services) -> LeaveOut:
    """Days left, days booked and every record behind them."""
    auth.require(READ, subject=SubjectRef(type="employee", id=str(employee_id)))
    return _leave_out(session, services, _employee(session, employee_id))


@router.post("/employees/{employee_id}/leave/opening", status_code=status.HTTP_201_CREATED)
def record_opening(
    employee_id: UUID, body: OpeningIn, auth: Auth, session: Db, services: Services
) -> LeaveOut:
    """Record what someone had left on a date. A later record replaces an earlier one."""
    employee, tables = _to_change(auth, session, services, employee_id)
    assert employee.joining_date is not None
    if not employee.joining_date <= body.as_of <= services.clock().date():
        raise _invalid("The date must be between the joining date and today.")
    days = {kind: getattr(body, kind.value) for kind in m.LeaveType}
    opening = Opening(body.as_of, {k.value: Fraction(v) for k, v in days.items()})
    if overdrawn(replace(read_record(session, employee), opening=opening), tables):
        raise _refuse("Leave already recorded after this date is more than this balance allows.")
    for kind, value in days.items():
        session.add(
            m.LeaveEntry(
                employee_id=employee.id,
                entry=m.LeaveEntryKind.OPENING,
                leave_type=kind,
                days=value,
                start_date=body.as_of,
                end_date=body.as_of,
                recorded_by=auth.user.email,
            )
        )
    _audit(
        session,
        auth,
        "hr.leave.opening",
        employee,
        {"as_of": body.as_of.isoformat(), **{k.value: str(v) for k, v in days.items()}},
    )
    session.commit()
    return _leave_out(session, services, employee)


@router.post("/employees/{employee_id}/leave", status_code=status.HTTP_201_CREATED)
def record_leave(
    employee_id: UUID, body: LeaveIn, auth: Auth, session: Db, services: Services
) -> LeaveOut:
    """Record leave taken or booked. Refused when there are not enough days or the rules forbid it."""
    employee, tables = _to_change(auth, session, services, employee_id)
    rule = tables["leave"]
    start, end = body.start_date, body.end_date
    assert employee.joining_date is not None
    if end < start:
        raise _invalid("The last day is before the first day.")
    if start.year != end.year:
        raise _invalid("Record leave across a year end as two entries, one for each year.")
    if body.half_day and start != end:
        raise _invalid("A half day has to start and end on the same date.")
    if start < employee.joining_date or (
        employee.last_working_day is not None and end > employee.last_working_day
    ):
        raise _invalid("These dates are outside this person's employment.")
    days = Fraction(working_days(start, end, _holidays(tables)))
    if not days:
        raise _invalid("There are no working days in these dates.")
    if body.half_day:
        days = Fraction(1, 2)

    record = read_record(session, employee)
    if not record.known:
        raise _refuse("Record this person's opening leave balance first.")
    if record.opening is not None and start <= record.opening.as_of:
        raise _refuse(
            f"The opening balance of {record.opening.as_of.isoformat()} already includes this leave."
        )
    clash = session.scalar(
        select(m.LeaveEntry.id).where(
            m.LeaveEntry.employee_id == employee.id,
            m.LeaveEntry.entry == m.LeaveEntryKind.TAKEN,
            m.LeaveEntry.cancelled_at.is_(None),
            m.LeaveEntry.start_date <= end,
            m.LeaveEntry.end_date >= start,
        )
    )
    if clash is not None:
        raise _refuse("Leave is already recorded on some of these dates.")
    if body.leave_type is m.LeaveType.EARNED:
        on_probation = employee.probation_end is not None and start < employee.probation_end
        if on_probation and not rule["earned_leave_usable_during_probation"]:
            raise _refuse("Earned leave cannot be used during probation.")
        if (
            employee.state is m.EmployeeState.NOTICE
            and rule["balances"]["earned_needs_approval_during_notice"]
            and not body.manager_approved
        ):
            raise _refuse("Earned leave during notice needs the manager's approval.")
    kind = body.leave_type.value
    wanted = replace(record, taken=(*record.taken, Taken(kind, start, days)))
    if overdrawn(wanted, tables):
        left = float(balances_on(start, record, tables)[kind])
        raise _refuse(
            f"Not enough {kind} leave: {left:g} days left on {start.isoformat()}, counting leave "
            f"already booked, and this needs {float(days):g}."
        )
    entry = m.LeaveEntry(
        employee_id=employee.id,
        entry=m.LeaveEntryKind.TAKEN,
        leave_type=body.leave_type,
        days=Decimal(str(float(days))),
        start_date=start,
        end_date=end,
        recorded_by=auth.user.email,
    )
    session.add(entry)
    session.flush()
    _audit(
        session,
        auth,
        "hr.leave.record",
        employee,
        {
            "entry_id": str(entry.id),
            "leave_type": kind,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "days": float(days),
            "manager_approved": body.manager_approved,
        },
    )
    session.commit()
    return _leave_out(session, services, employee)


@router.post("/employees/{employee_id}/leave/{entry_id}/cancel")
def cancel_leave(
    employee_id: UUID, entry_id: UUID, auth: Auth, session: Db, services: Services
) -> LeaveOut:
    """Cancel leave recorded by mistake or not taken. The record stays, marked as cancelled."""
    employee, _ = _to_change(auth, session, services, employee_id)
    entry = session.get(m.LeaveEntry, entry_id)
    if entry is None or entry.employee_id != employee.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This leave was not found.")
    if entry.entry is m.LeaveEntryKind.OPENING:
        raise _refuse("Record a new opening balance to correct this one.")
    if entry.cancelled_at is not None:
        raise _refuse("This leave is already cancelled.")
    entry.cancelled_at = services.clock()
    entry.cancelled_by = auth.user.email
    _audit(session, auth, "hr.leave.cancel", employee, {"entry_id": str(entry.id)})
    session.commit()
    return _leave_out(session, services, employee)
