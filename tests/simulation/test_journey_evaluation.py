"""The evaluation against states that are wrong on purpose. None of them may pass."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select, update

from relay.core.dsl.model import parse_definition
from relay.core.ledger import ledger
from relay.db import models as m
from relay.evaluation.probes import PROBES
from tests.simulation.journey import ADMIN, NEHA_EMAIL, Journey

pytestmark = pytest.mark.db


def _failed(row: m.RunEvaluation) -> dict[str, str]:
    return {c["check"]: c["result"] for c in row.checks if c["result"] not in ("pass", "not_applicable")}  # fmt: skip


def _said(row: m.RunEvaluation) -> str:
    return " ".join(r for c in row.checks for r in c["reasons"])


def _joiner(j: Journey) -> tuple[uuid.UUID, str]:
    run_id = j.joined()
    return run_id, str(j.employee(run_id).employee_code)


@pytest.mark.parametrize(
    ("breaks", "says"),
    [
        (lambda j, c: j.tamper("payroll", c, ctc_inr=1), "pay there is not the pay"),
        (lambda j, c: j.tamper("account", c), "0 active accounts"),
        (lambda j, c: j.tamper("laptop", c, status="lost"), "0 active laptops"),
        (lambda j, c: j.tamper("pf", c), "0 active registrations"),
        (
            lambda j, c: j.ordered_by_hand(c),
            "2 active laptops",
        ),
    ],
)
def test_a_joiner_whose_systems_disagree_is_not_verified(
    journey: Journey, breaks: Callable[[Journey, str], Any], says: str
) -> None:
    run_id, code = _joiner(journey)
    breaks(journey, code)
    row = journey.evaluate(run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED  # every step did succeed
    assert (row.verdict, row.outcome) == (m.EvaluationVerdict.NEEDS_REVIEW, "not_achieved")
    assert _failed(row) == {"business_result": "fail"} and says in _said(row)
    assert "987654" not in _said(row) and "Ira" not in _said(row)


def test_missing_bank_details_are_noticed(journey: Journey) -> None:
    run_id, _ = _joiner(journey)
    with journey.sessions.begin() as s:
        s.get_one(m.Person, journey.person(run_id).id).bank_account = None
    row = journey.evaluate(run_id)
    assert row.outcome == "not_achieved" and "Bank account number" in _said(row)


def test_a_document_called_verified_that_nobody_read_is_noticed(journey: Journey) -> None:
    run_id, _ = _joiner(journey)
    with journey.sessions.begin() as s:
        step = s.get_one(m.StepRun, journey.step(run_id, "extract_documents").id)
        step.output = {**step.output, "fields": {}}
    row = journey.evaluate(run_id)
    assert row.outcome == "not_achieved" and "nothing was read" in _said(row)


def test_an_outside_action_with_no_record_is_noticed(journey: Journey) -> None:
    run_id, _ = _joiner(journey)
    with journey.sessions.begin() as s:
        run = s.get_one(m.WorkflowRun, run_id)
        wf = parse_definition(s.scalars(
            select(m.WorkflowDefinition.yaml).where(
                m.WorkflowDefinition.name == "onboarding",
                m.WorkflowDefinition.version == run.definition_version,
            )
        ).one())  # fmt: skip
        step = next(x for x in wf.flat_steps() if x.id == "order_laptop")
        key = ledger.step_key(run, step, journey.step(run_id, "order_laptop").round)
        done = s.execute(
            update(m.IdempotencyLedger)
            .where(m.IdempotencyLedger.key == key)
            .values(key="elsewhere")
        )
        assert done.rowcount == 1  # type: ignore[attr-defined]
    row = journey.evaluate(run_id)
    assert _failed(row) == {"no_duplicates": "fail"} and "There is no record" in _said(row)


def test_a_leaver_who_can_still_sign_in_is_noticed(journey: Journey) -> None:
    _, code = _joiner(journey)
    run_id = journey.leaving(code)
    journey.decide(journey.task(run_id), "sign_off")
    journey.tamper("account", code, status="active")
    journey.tamper("card", code, status="active")
    row = journey.evaluate(run_id)
    assert row.outcome == "not_achieved" and "working account" in _said(row)
    assert "working card" in _said(row)


def test_an_approved_correction_that_was_not_made_is_noticed(journey: Journey) -> None:
    made = journey.login(NEHA_EMAIL).post(
        "/api/v1/data-requests",
        json={"type": "correction", "field": "phone", "new_value": "9811122233"},
    )
    journey.engine.run_until_idle()
    run_id = uuid.UUID(made.json()["run_id"])
    journey.decide(journey.task(run_id), "approve", "ok")
    journey.settle(1)
    with journey.sessions.begin() as s:
        request = s.get_one(m.DataRequest, uuid.UUID(made.json()["id"]))
        s.get_one(m.Person, request.person_id).phone = "9000000000"
    row = journey.evaluate(run_id)
    assert row.outcome == "not_achieved" and "9811122233" not in _said(row)


def test_a_probation_decision_that_was_not_written_down_is_noticed(journey: Journey) -> None:
    joined, _ = _joiner(journey)
    (run,) = journey.runs("onboarding_probation")
    journey.clock.advance(days=220)
    journey.settle(1)
    journey.decide(journey.task(run.id), "confirm")
    with journey.sessions.begin() as s:
        s.get_one(m.Employee, journey.employee(joined).id).probation_confirmed_on = None
    assert journey.evaluate(run.id).outcome == "not_achieved"


def test_a_system_that_does_not_answer_is_never_a_pass(journey: Journey) -> None:
    run_id, _ = _joiner(journey)
    journey.fault("payroll", "503")
    from relay.bootstrap import build_evaluator

    assert build_evaluator(journey.engine).evaluate_pending() == 0  # asked again for a while
    journey.clock.advance(hours=1)
    row = journey.evaluate(run_id)
    assert (row.verdict, row.outcome) == (m.EvaluationVerdict.NEEDS_REVIEW, "unable_to_verify")
    assert _failed(row) == {"business_result": "unable_to_verify"}


def test_a_stopped_onboarding_is_incomplete(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.engine.cancel_run(run_id, actor="human:test", reason="Withdrawn")
    row = journey.evaluate(run_id)
    assert row.outcome == "incomplete" and _failed(row)["business_result"] == "incomplete"


def test_metrics_tell_finished_from_verified(journey: Journey) -> None:
    good, _ = _joiner(journey)
    bad = journey.joined("Dev Patel")
    journey.tamper("payroll", str(journey.employee(bad).employee_code), ctc_inr=1)
    journey.evaluate(good)
    numbers = (
        journey.login(ADMIN).get("/api/v1/metrics/summary").json()["by_workflow"]["onboarding"]
    )
    assert (numbers["completed_runs"], numbers["verified_runs"]) == (2, 1)
    assert (numbers["unverified_runs"], numbers["verified_rate"]) == (1, 0.5)
    summary = journey.login(ADMIN).get("/api/v1/evaluations/summary").json()
    results = summary["by_workflow"]["onboarding"]["results"]
    assert results == {"verified": 1, "not_achieved": 1}


def test_every_promised_result_can_be_looked_up(journey: Journey) -> None:
    with journey.session() as s:
        texts = s.scalars(select(m.WorkflowDefinition.yaml)).all()
    named = {o.probe for text in texts for o in parse_definition(text).outcomes if o.probe}
    assert named and named <= set(PROBES)
