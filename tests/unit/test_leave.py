"""Leave balances: worked out from the rules and the records, and never guessed."""

from __future__ import annotations

import copy
from datetime import date
from fractions import Fraction as F
from pathlib import Path
from typing import Any

import pytest
import yaml

from relay.core.engine.sealed import unseal
from relay.rules.exit import unused_leave
from relay.rules.leave import (
    LeaveRecord,
    Opening,
    Taken,
    balances_on,
    half_days,
    leave_pay_inr,
    leave_to_pay,
    overdrawn,
    tracks_balances,
    working_days,
)

PACK = Path(__file__).resolve().parents[2] / "definitions" / "policies" / "labour_rules.yaml"
TABLES: dict[str, Any] = yaml.safe_load(PACK.read_text(encoding="utf-8"))["tables"]
V2_TABLES = copy.deepcopy(TABLES)
del V2_TABLES["leave"]["balances"]


def record(
    joining: date = date(2024, 4, 1),
    opening: Opening | None = None,
    *taken: Taken,
    known: bool = True,
) -> LeaveRecord:
    return LeaveRecord(joining, opening, taken, known)


def opening(as_of: date, earned: int = 10, casual: int = 4, sick: int = 5) -> Opening:
    return Opening(as_of, {"earned": F(earned), "casual": F(casual), "sick": F(sick)})


def left(day: date, rec: LeaveRecord) -> tuple[float, float, float]:
    found = balances_on(day, rec, TABLES)
    return float(found["earned"]), float(found["casual"]), float(found["sick"])


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 4, 1), (0, 6, 6)),  # joined in April: 9 of 12 months of the yearly leave
        (date(2026, 4, 29), (0, 6, 6)),
        (date(2026, 4, 30), (1.5, 6, 6)),  # the first month of service is complete
        (date(2026, 12, 31), (13.5, 6, 6)),
        (date(2027, 1, 1), (13.5, 8, 8)),  # earned leave carries over, the rest starts again
        (date(2027, 3, 31), (18, 8, 8)),  # one full year of service: 18 days
    ],
)
def test_a_new_joiner_earns_leave_month_by_month(
    day: date, expected: tuple[float, float, float]
) -> None:
    assert left(day, record(date(2026, 4, 1))) == expected


def test_an_opening_balance_replaces_everything_before_it() -> None:
    rec = record(
        date(2024, 4, 1),
        opening(date(2026, 11, 9)),
        Taken("earned", date(2026, 11, 9), F(3)),  # already inside the opening figure
        Taken("earned", date(2026, 11, 10), F(2)),
    )
    assert left(date(2026, 11, 9), rec) == (10, 4, 5)
    assert left(date(2026, 11, 30), rec) == (9.5, 4, 5)  # -2 taken, +1.5 for November


def test_earned_leave_above_the_carry_forward_limit_lapses_at_the_year_end() -> None:
    rec = record(date(2020, 1, 1), opening(date(2026, 12, 1), earned=40))
    assert left(date(2026, 12, 31), rec)[0] == 41.5
    assert left(date(2027, 1, 1), rec)[0] == 30


def test_leave_later_than_the_day_asked_about_is_not_counted_yet() -> None:
    rec = record(
        date(2024, 4, 1), opening(date(2026, 11, 9)), Taken("sick", date(2026, 12, 7), F(1))
    )
    assert left(date(2026, 12, 6), rec)[2] == 5
    assert left(date(2026, 12, 7), rec)[2] == 4


def test_overdrawn_looks_at_every_moment_not_only_the_end() -> None:
    start = opening(date(2026, 11, 9), earned=1)
    later = Taken("earned", date(2026, 12, 1), F(2))  # 1 + 1.5 earned by then
    assert not overdrawn(record(date(2024, 4, 1), start, later), TABLES)
    earlier = Taken("earned", date(2026, 11, 16), F(1))  # fits today, but uses what is booked
    assert overdrawn(record(date(2024, 4, 1), start, earlier, later), TABLES)
    too_soon = Taken("earned", date(2026, 11, 16), F(2))  # only covered later in the month
    assert overdrawn(record(date(2024, 4, 1), start, too_soon), TABLES)


def test_working_days_skip_weekends_and_holidays() -> None:
    assert working_days(date(2026, 11, 13), date(2026, 11, 17)) == 3  # Fri to Tue
    assert working_days(date(2026, 11, 13), date(2026, 11, 17), [date(2026, 11, 16)]) == 2
    assert working_days(date(2026, 11, 14), date(2026, 11, 15)) == 0


def test_days_round_down_to_a_half() -> None:
    assert [half_days(F(n, 4)) for n in (4, 5, 6, 7)] == [1, 1, F(3, 2), F(3, 2)]


def test_only_earned_leave_is_paid_on_exit() -> None:
    rec = record(date(2024, 4, 1), opening(date(2026, 11, 9)))
    assert leave_to_pay(rec, date(2026, 11, 30), TABLES) == F(23, 2)
    assert leave_pay_inr(52_000, F(23, 2), TABLES) == 23_000


def test_leave_booked_past_the_last_day_only_uses_the_days_up_to_it() -> None:
    booked = Taken("earned", date(2026, 11, 16), F(10), date(2026, 11, 27))
    rec = record(date(2024, 4, 1), opening(date(2026, 11, 9)), booked)
    assert leave_to_pay(rec, date(2026, 11, 18), TABLES) == 7  # Mon to Wed used
    assert leave_to_pay(rec, date(2026, 11, 13), TABLES) == 10  # not started


def test_an_unknown_balance_is_reported_and_never_guessed() -> None:
    rec = record(known=False)
    assert leave_to_pay(rec, date(2026, 11, 30), TABLES) is None
    out = unused_leave(rec, date(2026, 11, 30), 50_000, TABLES)
    assert out["amount_inr"] is None and out["to_pay"].startswith("Not known")


def test_older_labour_rules_keep_working_without_leave_balances() -> None:
    rec = record(date(2024, 4, 1), opening(date(2026, 11, 9)))
    assert not tracks_balances(V2_TABLES)
    out = unused_leave(rec, date(2026, 11, 30), 50_000, V2_TABLES)
    assert out["amount_inr"] is None and out["to_pay"].startswith("Not worked out")


def test_the_amount_is_sealed_and_missing_pay_leaves_it_to_payroll() -> None:
    rec = record(date(2024, 4, 1), opening(date(2026, 11, 9)))
    paid = unused_leave(rec, date(2026, 11, 30), 52_000, TABLES)
    assert "23000" not in str(paid) and unseal(paid["amount_inr"]) == 23_000
    assert unused_leave(rec, date(2026, 11, 30), None, TABLES)["amount_inr"] is None
