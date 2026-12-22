"""Rule functions (PRD 12.5): date math, decision tables, citations; sealed values; agent actors."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from relay.core.engine.sealed import is_sealed, seal_value, unseal
from relay.core.policy import ActionRequest, Actor, PolicyService
from relay.core.policy.evaluate import evaluate
from relay.rules.exit import ExitRules
from relay.rules.it import select_laptop
from relay.rules.labour import (
    add_months,
    completed_years,
    compute_onboarding_terms,
    gratuity_inr,
    gratuity_service_years,
    next_working_day,
)

POLICIES = Path(__file__).resolve().parents[2] / "definitions" / "policies"
TABLES = yaml.safe_load((POLICIES / "labour_rules.yaml").read_text(encoding="utf-8"))["tables"]
V1_GRATUITY_KEYS = {
    "source", "min_continuous_service_years", "formula", "ceiling_inr", "paid_only_after",
}  # fmt: skip
days = st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 12, 31))


@given(days, st.integers(min_value=0, max_value=36))
def test_add_months_lands_in_the_right_month_and_never_overflows(start: date, months: int) -> None:
    end = add_months(start, months)
    assert (end.year * 12 + end.month) - (start.year * 12 + start.month) == months
    assert end.day <= start.day
    assert (
        end.day == start.day or (end + timedelta(days=1)).month != end.month
    )  # clamped to month end


def test_add_months_clamps_month_ends_and_leap_years() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2027, 8, 31), 6) == date(2028, 2, 29)  # leap year
    assert add_months(date(2026, 10, 31), 6) == date(2027, 4, 30)


@given(days)
def test_next_working_day_is_a_weekday_within_three_days(day: date) -> None:
    nxt = next_working_day(day)
    assert nxt.weekday() < 5 and 0 <= (nxt - day).days <= 2


def test_next_working_day_skips_holidays() -> None:
    friday = date(2026, 11, 13)
    assert next_working_day(friday, [friday]) == date(2026, 11, 16)


@pytest.mark.parametrize(
    ("grade", "months", "notice"), [("G2", 6, 30), ("G4", 3, 90), ("X9", 6, 60)]
)
def test_terms_come_from_the_tables_and_cite_them(grade: str, months: int, notice: int) -> None:
    terms = compute_onboarding_terms("2026-11-14", grade, TABLES)  # a Saturday
    assert terms["probation_months"] == months
    assert terms["notice_days_after_probation"] == notice
    assert terms["first_working_day"] == "2026-11-16"
    assert terms["joining_date"] == "2026-11-14"  # the approved offer date is never changed
    assert terms["probation_end"] == add_months(date(2026, 11, 14), months).isoformat()
    assert TABLES["probation_months_by_grade"]["source"] in terms["sources"]


def test_changing_the_table_changes_the_answer() -> None:
    tables = {**TABLES, "probation_months_by_grade": {"source": "x", "rows": {"default": 2}}}
    assert compute_onboarding_terms("2026-11-16", "G1", tables)["probation_months"] == 2


def test_gratuity_needs_five_years_and_respects_the_ceiling() -> None:
    assert gratuity_inr(50000, 4, TABLES)["amount_inr"] == 0
    five = gratuity_inr(52000, 5, TABLES)
    assert five["eligible"] and five["amount_inr"] == 52000 * 15 * 5 // 26
    assert gratuity_inr(10_000_000, 30, TABLES)["amount_inr"] == TABLES["gratuity"]["ceiling_inr"]
    assert five["paid_only_after"] == "payroll.fnf.signoff"


@pytest.mark.parametrize(
    ("joining", "last", "completed", "counted"),
    [
        (date(2021, 1, 1), date(2025, 12, 30), 4, 5),  # one day short of five years
        (date(2021, 1, 1), date(2025, 12, 31), 5, 5),  # exactly five years
        (date(2020, 2, 29), date(2025, 2, 27), 4, 5),  # joined on a leap day
        (date(2020, 2, 29), date(2025, 2, 28), 5, 5),
        (date(2021, 1, 1), date(2026, 6, 30), 5, 5),  # six months to the day: not more than six
        (date(2021, 1, 1), date(2026, 7, 1), 5, 6),  # one day over six months
        (date(2021, 1, 1), date(2026, 11, 30), 5, 6),
        (date(2020, 8, 31), date(2026, 2, 27), 5, 5),  # half-year mark falls on 28 Feb
        (date(2020, 8, 31), date(2026, 2, 28), 5, 6),
        (date(2026, 1, 1), date(2026, 1, 1), 0, 0),
    ],
)
def test_a_final_part_year_over_six_months_counts_as_a_year(
    joining: date, last: date, completed: int, counted: int
) -> None:
    assert completed_years(joining, last) == completed
    assert gratuity_service_years(joining, last, TABLES) == counted


@pytest.mark.parametrize(
    ("last", "eligible"), [(date(2025, 12, 30), False), (date(2025, 12, 31), True)]
)
def test_exactly_five_years_is_eligible(last: date, eligible: bool) -> None:
    joining = date(2021, 1, 1)
    result = gratuity_inr(
        52000,
        completed_years(joining, last),
        TABLES,
        gratuity_service_years(joining, last, TABLES),
    )
    assert result["eligible"] is eligible
    assert result["amount_inr"] == (150_000 if eligible else 0)


def test_version_1_of_the_rules_keeps_its_own_behaviour() -> None:
    """A labour_rules v1 activated in the database has no rounding rule: whole years only."""
    old = {"gratuity": {k: v for k, v in TABLES["gratuity"].items() if k in V1_GRATUITY_KEYS}}
    joining, last = date(2021, 1, 1), date(2026, 11, 30)
    assert gratuity_service_years(joining, last, old) == 5
    assert gratuity_inr(50000, 5, old)["amount_inr"] == 144_230


@pytest.mark.parametrize(
    ("keys", "counted", "pay_by"),
    [(set(TABLES["gratuity"]), 6, "2026-12-30"), (V1_GRATUITY_KEYS, 5, None)],
)
@pytest.mark.parametrize("ctc", [{"annual_inr": 1_200_000}, None])
def test_fnf_inputs_work_on_both_versions_of_the_rules(
    monkeypatch: pytest.MonkeyPatch,
    keys: set[str],
    counted: int,
    pay_by: str | None,
    ctc: dict[str, int] | None,
) -> None:
    gratuity = {k: v for k, v in TABLES["gratuity"].items() if k in keys}
    leaver = SimpleNamespace(
        id=None, person_id=None, joining_date=date(2021, 1, 1), ctc_approved=ctc
    )
    rules = ExitRules(MagicMock(), lambda: {**TABLES, "gratuity": gratuity})
    monkeypatch.setattr(rules, "_employee", lambda _session, _id: (leaver, None))
    out = rules.compute_fnf_inputs("any", "2026-11-30", 0)["gratuity"]
    assert out["eligible"]
    assert (out["service_years_counted"], out["pay_by"]) == (counted, pay_by)


def test_rounding_raises_the_amount_but_never_the_eligibility() -> None:
    assert gratuity_inr(50000, 5, TABLES, 6)["amount_inr"] == 173_076
    almost = gratuity_inr(50000, 4, TABLES, 5)  # 4 years 8 months
    assert not almost["eligible"] and almost["amount_inr"] == 0


def test_laptop_spec_by_grade_with_a_default() -> None:
    assert select_laptop("G5")["price_inr"] > 150000  # crosses the approvals threshold
    assert select_laptop("G2")["price_inr"] < 150000
    assert select_laptop("unknown") == select_laptop("G1")
    assert select_laptop("G3")["sources"]


def test_sealed_values_round_trip_and_hide_the_value() -> None:
    sealed = seal_value(1200000)
    assert is_sealed(sealed) and "1200000" not in str(sealed)
    nested = {"ctc_inr": sealed, "docs": [seal_value({"pan": "ABCPS1234K"})], "plain": 1}
    assert unseal(nested) == {"ctc_inr": 1200000, "docs": [{"pan": "ABCPS1234K"}], "plain": 1}


@pytest.mark.db
def test_an_agent_gets_only_principal_and_skill_allowlist(db_session) -> None:  # type: ignore[no-untyped-def]
    policy = PolicyService()
    agent = Actor(type="agent", id="skill:comms_drafter", allowed_actions=["comms.manager_brief"])

    def decide(action: str) -> str:
        req = ActionRequest(action=action, actor=agent, principal_roles=["system"])
        return evaluate(req, policy.context(db_session)).effect

    assert decide("comms.manager_brief") == "ALLOW"
    assert decide("payroll.employee.setup") == "DENY"  # the principal may, the skill may not
