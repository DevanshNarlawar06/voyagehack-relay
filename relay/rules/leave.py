"""Leave balances (PRD 12.5): worked out from an opening figure, what was earned and what was taken.

Nothing stores a balance. It is recomputed from the records and the `labour_rules` leave table, so
it can always be explained. Someone whose opening figure was never recorded has no balance here:
the functions say so instead of guessing, because the figure ends up in a settlement.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.db import models as m
from relay.rules.labour import add_months, next_working_day

_ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Opening:
    """The balance someone had at the end of `as_of`, before Relay tracked their leave."""

    as_of: date
    days: Mapping[str, Fraction]


@dataclass(frozen=True)
class Taken:
    """Leave taken or booked, counted on its first day."""

    leave_type: str
    start: date
    days: Fraction
    end: date | None = None  # None: one day


@dataclass(frozen=True)
class LeaveRecord:
    """What is recorded for one employee. `known` is False when no starting point exists."""

    joining: date | None
    opening: Opening | None
    taken: tuple[Taken, ...]
    known: bool


def tracks_balances(tables: Mapping[str, Any]) -> bool:
    """Whether the active rules say how balances work. labour_rules before v3 does not."""
    return "balances" in tables["leave"]


def half_days(days: Fraction) -> Fraction:
    """`days` rounded down to a half day."""
    return Fraction(days * 2 // 1, 2)


def working_days(start: date, end: date, holidays: Iterable[date] = ()) -> int:
    """Working days from `start` to `end`, both included (weekends and holidays skipped)."""
    closed = tuple(holidays)
    span = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return sum(1 for day in span if next_working_day(day, closed) == day)


def _timeline(
    joining: date,
    until: date,
    tables: Mapping[str, Any],
    opening: Opening | None,
    taken: Iterable[Taken],
) -> Iterator[dict[str, Fraction]]:
    """The balances after each event up to `until`, oldest first."""
    leave = tables["leave"]
    rule = leave["balances"]
    yearly = {kind: Fraction(str(d)) for kind, d in leave["annual_entitlement_days"].items()}
    monthly = [kind for kind in yearly if kind in rule["earned_monthly"]]
    upfront = [kind for kind in yearly if kind not in rule["earned_monthly"]]
    balances = {kind: Fraction(0) for kind in yearly}
    # (day, order, leave type, change). Order: the year turns, then leave is credited, then taken.
    events: list[tuple[date, int, str, Fraction]] = []
    if opening is None:
        start = joining - _ONE_DAY
        for kind in upfront:  # the joining year is pro-rated by the months left in it
            part = half_days(yearly[kind] * (13 - joining.month) / 12)
            events.append((joining, 1, kind, part))
    else:
        start = opening.as_of
        balances.update({k: Fraction(v) for k, v in opening.days.items() if k in balances})
    month = 1
    while (earned_on := add_months(joining, month) - _ONE_DAY) <= until:
        if earned_on > start:
            events += [(earned_on, 1, kind, yearly[kind] / 12) for kind in monthly]
        month += 1
    for year in range(start.year + 1, until.year + 1):
        new_year = date(year, 1, 1)
        if new_year <= joining:
            continue
        events += [(new_year, 0, kind, Fraction(0)) for kind in yearly]
        events += [(new_year, 1, kind, yearly[kind]) for kind in upfront]
    events += [
        (t.start, 2, t.leave_type, -t.days)
        for t in taken
        if start < t.start <= until and t.leave_type in balances
    ]
    yield dict(balances)
    for _, order, kind, change in sorted(events, key=lambda e: e[:3]):
        if order == 0:
            most = Fraction(str(rule["carry_forward_max_days"].get(kind, 0)))
            balances[kind] = min(balances[kind], most)
        else:
            balances[kind] += change
        yield dict(balances)


def balances_on(day: date, record: LeaveRecord, tables: Mapping[str, Any]) -> dict[str, Fraction]:
    """Days left of each leave type at the end of `day`, in half days."""
    assert record.joining is not None
    last: dict[str, Fraction] = {}
    for step in _timeline(record.joining, day, tables, record.opening, record.taken):
        last = step
    return {kind: half_days(days) for kind, days in last.items()}


def overdrawn(record: LeaveRecord, tables: Mapping[str, Any]) -> bool:
    """Whether the recorded leave ever uses more days than there were at that moment."""
    assert record.joining is not None
    until = max((t.start for t in record.taken), default=record.joining)
    steps = _timeline(record.joining, until, tables, record.opening, record.taken)
    return any(days < 0 for step in steps for days in step.values())


def read_record(s: Session, employee: m.Employee) -> LeaveRecord:
    """An employee's leave from the system of record.

    Leave is known from a recorded opening figure, or from the first day for people Relay
    onboarded. The latest opening figure wins, and already includes leave taken up to its date.
    """
    rows = s.scalars(
        select(m.LeaveEntry)
        .where(m.LeaveEntry.employee_id == employee.id, m.LeaveEntry.cancelled_at.is_(None))
        .order_by(m.LeaveEntry.created_at)
    ).all()
    openings = [r for r in rows if r.entry is m.LeaveEntryKind.OPENING]
    opening = None
    if openings:
        latest = openings[-1].start_date, openings[-1].created_at
        same = [r for r in openings if (r.start_date, r.created_at) == latest]
        opening = Opening(latest[0], {r.leave_type.value: Fraction(r.days) for r in same})
    onboarded_here = (
        s.scalar(select(m.Candidate.id).where(m.Candidate.person_id == employee.person_id))
        is not None
    )
    return LeaveRecord(
        joining=employee.joining_date,
        opening=opening,
        taken=tuple(
            Taken(r.leave_type.value, r.start_date, Fraction(r.days), r.end_date)
            for r in rows
            if r.entry is m.LeaveEntryKind.TAKEN
        ),
        known=employee.joining_date is not None and (opening is not None or onboarded_here),
    )


def leave_to_pay(record: LeaveRecord, last_day: date, tables: Mapping[str, Any]) -> Fraction | None:
    """Unused days to pay out on exit, or None when the balance is not known."""
    if not record.known or not tracks_balances(tables):
        return None
    paid = tables["leave"]["balances"]["paid_out_on_exit"]
    holidays = [date.fromisoformat(d) for d in tables.get("holidays", {}).get("dates", [])]
    # Leave booked past the last day only uses the days up to it.
    taken = tuple(
        replace(t, days=Fraction(working_days(t.start, last_day, holidays)))
        if t.end is not None and t.start <= last_day < t.end
        else t
        for t in record.taken
    )
    left = balances_on(last_day, replace(record, taken=taken), tables)
    return sum((max(Fraction(0), left[kind]) for kind in paid), Fraction(0))


def leave_pay_inr(monthly_basic_da_inr: int, days: Fraction, tables: Mapping[str, Any]) -> int:
    """Pay for unused leave: one day is a month's basic and DA over the table's working days."""
    divisor = int(tables["leave"]["balances"]["paid_days_in_month"])
    return int(monthly_basic_da_inr * days / divisor)
