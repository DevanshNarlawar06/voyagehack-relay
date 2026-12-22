"""Labour rule functions (PRD 12.5). Pure: every value comes from the `labour_rules` tables.

Each result carries `sources`, the `source` citation of every table it read, so an audit event
for the step shows which clause produced the number.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Any


def add_months(start: date, months: int) -> date:
    """`start` plus `months` calendar months, clamped to the month's last day (31 Jan + 1 = 28/29 Feb)."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def next_working_day(day: date, holidays: Iterable[date] = ()) -> date:
    """`day` itself if it is a working day, else the next one (Saturday, Sunday, holidays skipped)."""
    closed = set(holidays)
    while day.weekday() >= 5 or day in closed:
        day += timedelta(days=1)
    return day


def _by_grade(table: Mapping[str, Any], grade: str) -> Any:
    rows = table.get("rows", table.get("by_grade", table))
    return rows.get(grade, rows["default"])


def compute_onboarding_terms(
    joining_date: str, grade: str, tables: Mapping[str, Any]
) -> dict[str, Any]:
    """Joining terms: first working day, probation end, notice terms and leave accrual start.

    The offer's joining date is never changed (it is part of the approved offer); if it falls on a
    weekend or holiday, `first_working_day` says when the joiner actually starts.
    """
    joining = date.fromisoformat(joining_date)
    holidays = [date.fromisoformat(d) for d in tables.get("holidays", {}).get("dates", [])]
    probation = tables["probation_months_by_grade"]
    notice = tables["notice_days"]
    leave = tables["leave"]
    months = int(_by_grade(probation, grade))
    first_day = next_working_day(joining, holidays)
    sources = [probation["source"], notice["source"], leave["source"]]
    if holidays:
        sources.append(tables["holidays"]["source"])
    return {
        "joining_date": joining.isoformat(),
        "first_working_day": first_day.isoformat(),
        "probation_months": months,
        "probation_end": add_months(joining, months).isoformat(),
        "notice_days_during_probation": int(notice["during_probation"]),
        "notice_days_after_probation": int(_by_grade(notice, grade)),
        "leave_accrual_starts": joining.isoformat(),
        "earned_leave_usable_during_probation": bool(leave["earned_leave_usable_during_probation"]),
        "leave_entitlement_days": dict(leave["annual_entitlement_days"]),
        "sources": sources,
    }


def completed_years(joining: date, last: date) -> int:
    """Whole years of continuous service, counting the last working day as a day of service.

    Joining on 1 Jan 2021 and leaving on 31 Dec 2025 is five full years.
    """
    end = last + timedelta(days=1)
    years = end.year - joining.year
    if (end.month, end.day) < (joining.month, joining.day):
        years -= 1
    return max(0, years)


def gratuity_service_years(joining: date, last: date, tables: Mapping[str, Any]) -> int:
    """Years that count towards the gratuity amount: a long enough final part-year is a full year.

    The last working day is itself a day of service, so working on the six-month mark is already
    more than six months. This never decides eligibility, which needs completed years. A pack
    without the rounding rule (labour_rules v1, still activatable) counts completed years only.
    """
    years = completed_years(joining, last)
    months = tables["gratuity"].get("part_year_rounds_up_after_months")
    if months is None:
        return years
    return years + 1 if last >= add_months(joining, years * 12 + int(months)) else years


def gratuity_inr(
    last_drawn_basic_da_inr: int,
    completed_years: int,
    tables: Mapping[str, Any],
    service_years: int | None = None,
) -> dict[str, Any]:
    """Gratuity as an F&F input (Code on Social Security s.53). Never paid without F&F sign-off.

    `completed_years` decides eligibility; `service_years` (rounded, defaults to the completed
    years) decides the amount.
    """
    counted = completed_years if service_years is None else service_years
    rule = tables["gratuity"]
    eligible = completed_years >= int(rule["min_continuous_service_years"])
    amount = (
        min(last_drawn_basic_da_inr * 15 * counted // 26, int(rule["ceiling_inr"]))
        if eligible
        else 0
    )
    return {
        "eligible": eligible,
        "service_years_counted": counted,
        "amount_inr": amount,
        "paid_only_after": rule["paid_only_after"],
        "sources": [rule["source"]],
    }
