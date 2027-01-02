"""The seven checks on a finished run, each against hand-made facts. No database."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from relay.config import EvaluationConfig, get_config
from relay.db.models import (
    EvaluationVerdict,
    HumanTaskKind,
    LedgerStatus,
    RunStatus,
    StepKind,
    StepStatus,
)
from relay.evaluation.checks import (
    Check,
    RunFacts,
    StepFacts,
    TaskFacts,
    evaluate_run,
    working_time,
)

T0 = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
SETTINGS = EvaluationConfig.model_validate(
    {
        "version": 1,
        "ai_sample_percent": 0,
        "targets": {
            "default": {"working_hours": 10, "variable_cost_inr": 5},
            "workflows": {"exit": {"working_hours": 1, "variable_cost_inr": 5}},
        },
    }
)


def step(step_id: str = "create_record", **fields: Any) -> StepFacts:
    values: dict[str, Any] = {
        "kind": StepKind.RULE,
        "action": "employee.create",
        "status": StepStatus.SUCCEEDED,
        "decision_effect": "ALLOW",
        "started_at": T0,
        "finished_at": T0 + timedelta(hours=1),
        **fields,
    }
    return StepFacts(step_id=step_id, **values)


def run(*steps: StepFacts, **fields: Any) -> RunFacts:
    values: dict[str, Any] = {
        "run_id": uuid.UUID(int=1),
        "workflow": "onboarding",
        "status": RunStatus.COMPLETED,
        **fields,
    }
    return RunFacts(steps=steps or (step(),), **values)


def check(facts: RunFacts, name: str) -> Check:
    return next(c for c in evaluate_run(facts, SETTINGS).checks if c.check == name)


def test_a_clean_run_passes_and_says_what_did_not_apply() -> None:
    result = evaluate_run(run(), SETTINGS)
    assert result.verdict is EvaluationVerdict.PASS
    assert {c.check: c.result for c in result.checks} == {
        "outcome": "pass",
        "business_result": "not_applicable",  # this workflow promises nothing to check
        "rules": "pass",
        "ai_quality": "not_applicable",
        "no_duplicates": "not_applicable",
        "privacy": "not_applicable",
        "time_and_cost": "pass",
    }


def test_one_failed_check_needs_review_and_gives_a_reason() -> None:
    result = evaluate_run(run(variable_cost_inr=Decimal("5.01")), SETTINGS)
    assert result.verdict is EvaluationVerdict.NEEDS_REVIEW
    assert [c.reasons for c in result.checks if c.result == "fail"] == [
        ["Cost ₹5.01; the target is ₹5.00."]
    ]


@pytest.mark.parametrize(
    ("facts", "reason"),
    [
        (run(status=RunStatus.CANCELLED), "The run was cancelled before it finished."),
        (
            run(step(status=StepStatus.FAILED), status=RunStatus.FAILED),
            "Create record failed.",
        ),
        (
            run(step(status=StepStatus.SKIPPED)),
            "Create record was skipped without a condition allowing it.",
        ),
        (run(step(status=None)), "Create record did not finish."),
    ],
)
def test_outcome_failures(facts: RunFacts, reason: str) -> None:
    assert check(facts, "outcome").reasons == [reason]


def test_a_step_skipped_by_its_condition_is_fine() -> None:
    facts = run(step(), step("buyout", status=StepStatus.SKIPPED, conditional=True))
    assert check(facts, "outcome").result == "pass"


@pytest.mark.parametrize(
    ("effect", "reason"),
    [
        (None, "Create record has no policy decision on record."),
        ("DENY", "Create record went ahead without being allowed."),
        ("REQUIRE_HUMAN", "Create record went ahead without being allowed."),
    ],
)
def test_every_finished_step_needs_an_allowed_decision(effect: str | None, reason: str) -> None:
    assert check(run(step(decision_effect=effect)), "rules").reasons == [reason]


def test_a_reserved_decision_needs_its_approver() -> None:
    accept = step("accept", kind=StepKind.HUMAN, action="employment.resignation.accept")
    decided = TaskFacts("accept", HumanTaskKind.RESERVED_DECISION, "accept", by_person=True)
    assert check(run(accept, tasks=(decided,)), "rules").result == "pass"
    # Finished through a late-task override by someone else: not the approver's decision.
    late = replace(decided, kind=HumanTaskKind.EXCEPTION, option="override")
    for tasks in ((), (late,), (replace(decided, by_person=False),)):
        assert check(run(accept, tasks=tasks), "rules").reasons == [
            "Accept is a reserved decision, but no approver decided it."
        ]


def test_an_action_the_policy_reserved_at_the_time_counts_too() -> None:
    facts = run(step(), reserved_actions=frozenset({"employee.create"}))
    assert check(facts, "rules").result == "fail"


def test_a_corrected_ai_answer_is_an_error_but_an_accepted_one_is_not() -> None:
    ai = step("read_documents", kind=StepKind.SKILL)
    task = TaskFacts("read_documents", HumanTaskKind.LOW_CONFIDENCE, "accept", True, True)
    assert check(run(ai, tasks=(task,)), "ai_quality").result == "pass"
    for option in ("override", "retry", "fail"):
        assert check(run(ai, tasks=(replace(task, option=option),)), "ai_quality").reasons == [
            "A person did not accept the AI's answer in read documents."
        ]
    # The AI gave no answer and asked for help, so there was nothing to correct.
    helped = replace(task, option="override", had_ai_answer=False)
    assert check(run(ai, tasks=(helped,)), "ai_quality").result == "pass"


def test_duplicates_and_unknown_outside_actions() -> None:
    order = step("order_laptop", kind=StepKind.CONNECTOR, ledger=LedgerStatus.SUCCEEDED)
    assert check(run(order), "no_duplicates").result == "pass"
    assert check(run(order, duplicated_steps=("order_laptop",)), "no_duplicates").reasons == [
        "Order laptop happened more than once outside Relay."
    ]
    assert check(run(replace(order, ledger=LedgerStatus.PENDING)), "no_duplicates").reasons == [
        "It is not known whether order laptop happened outside Relay."
    ]


def test_unmasked_data_is_named_by_kind_only() -> None:
    assert check(run(ai_messages=2), "privacy").result == "pass"
    assert check(run(ai_messages=2, unmasked=(("Email", 1),)), "privacy").reasons == [
        "Email was not masked in 1 message to the AI model."
    ]


def test_working_time_leaves_out_waits_and_counts_overlaps_once() -> None:
    hours = timedelta(hours=1)
    steps = [
        step("a", started_at=T0, finished_at=T0 + 2 * hours),
        step("b", started_at=T0 + hours, finished_at=T0 + 3 * hours),
        step("inside", started_at=T0 + hours, finished_at=T0 + 2 * hours),
        step("wait", kind=StepKind.WAIT, started_at=T0, finished_at=T0 + 900 * hours),
        step("later", started_at=T0 + 800 * hours, finished_at=T0 + 801 * hours),
        step("never", started_at=None, finished_at=None),
    ]
    assert working_time(steps) == 4 * hours


def test_time_uses_the_workflows_own_target_and_its_time_limits() -> None:
    slow = step(finished_at=T0 + timedelta(hours=2))
    assert check(run(slow), "time_and_cost").result == "pass"
    assert check(run(slow, workflow="exit"), "time_and_cost").reasons == [
        "Took 2.0 working hours; the target is 1."
    ]
    assert check(run(late_steps=("create_record",)), "time_and_cost").reasons == [
        "Create record went past its time limit."
    ]


def test_the_sample_is_repeatable_and_near_its_size() -> None:
    settings = SETTINGS.model_copy(update={"ai_sample_percent": 10})
    ai = step(kind=StepKind.SKILL)

    def sampled(number: int, *steps: StepFacts) -> bool:
        return evaluate_run(run(*steps, run_id=uuid.UUID(int=number)), settings).sampled

    first = [sampled(n, ai) for n in range(2000)]
    assert first == [sampled(n, ai) for n in range(2000)]
    assert 150 <= sum(first) <= 250
    assert not any(sampled(n, step()) for n in range(200))  # no AI step, nothing to check


def test_a_settled_mismatch_always_joins_the_sample() -> None:
    ai = step(kind=StepKind.SKILL)
    settled = TaskFacts("cross_check", HumanTaskKind.CONFLICT, "override", True)
    result = evaluate_run(run(ai, tasks=(settled,)), SETTINGS)
    assert (result.verdict, result.sampled) == (EvaluationVerdict.PASS, True)


def test_shipped_settings_cover_a_workflow_they_do_not_name() -> None:
    settings = get_config().evaluation
    assert settings.target_for("some_new_workflow") == settings.targets.default
