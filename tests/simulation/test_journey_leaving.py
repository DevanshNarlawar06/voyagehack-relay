"""Leaving: nobody is called gone while a door is still open, and no exit hangs on a laptop."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from relay.db import models as m
from tests.simulation.journey import FINANCE, HR, Journey

pytestmark = pytest.mark.db
GONE = {
    "account": ["disabled"],
    "laptop": ["recovered"],
    "card": ["revoked"],
    "payroll": ["exiting"],
    "pf": ["active"],
}


def _code(j: Journey, run_id: uuid.UUID) -> str:
    return str(j.employee(run_id).employee_code)


def _sign(j: Journey, run_id: uuid.UUID) -> None:
    j.decide(j.task(run_id, "payroll.fnf.signoff"), "sign_off")
    j.settle(2)


def test_a_leaver_is_closed_everywhere_and_verified(journey: Journey) -> None:
    joined = journey.joined()
    code = _code(journey, joined)
    run_id = journey.leaving(code)
    assert journey.external(code) == GONE
    assert journey.employee(joined).state is not m.EmployeeState.EXITED  # not before finance
    _sign(journey, run_id)
    assert journey.employee(joined).state is m.EmployeeState.EXITED
    assert journey.evaluate(run_id).outcome == "verified"
    assert journey.intact()


def test_two_resignations_are_one_exit(journey: Journey) -> None:
    first = journey.resign("TBO1019")
    second = journey.resign("TBO1019", last_day="2027-01-20")
    assert second["existing"] == first["run_ids"]
    assert len(journey.runs("exit")) == 1 and len(journey.tasks()) == 1


def test_the_manager_sees_who_resigned_when_and_why(journey: Journey) -> None:
    run_id = uuid.UUID(journey.resign("TBO1019")["run_ids"][0])
    task = journey.task(run_id)
    shown = journey.shown(task)
    facts = shown["context_packet"]["facts"]
    assert shown["title"] == "Accept this resignation" and "TBO1019" in facts["Employee"]
    assert facts["Last day asked for"] == "2026-12-20" and facts["Reason given"] == "Moving city"
    assert shown["sla_due_at"] and shown["context_packet"]["choices"][0]["effect"]
    manager = journey.login(journey.email_for(task))
    assert shown["may_open_run"] and manager.get(f"/api/v1/runs/{run_id}").status_code == 200
    after = journey.decide(task, "accept")
    assert after.status_code == 200
    step = manager.get(f"/api/v1/tasks/{task.id}/result").json()
    assert "nobody has to act" in step["summary"] or step["waiting_on"]


def test_finance_sees_what_it_signs_and_can_send_it_back(journey: Journey) -> None:
    code = _code(journey, journey.joined())
    run_id = journey.leaving(code)
    task = journey.task(run_id, "payroll.fnf.signoff")
    shown = journey.shown(task)
    assert "Ira Menon" in shown["context_packet"]["facts"]["Employee"]
    assert shown["context_packet"]["hidden_facts"]
    amounts = journey.login(FINANCE).post(f"/api/v1/tasks/{task.id}/reveal").json()
    assert any("₹" in str(v) for v in amounts.values())
    assert journey.login(HR).post(f"/api/v1/tasks/{task.id}/reveal").status_code == 403
    journey.decide(task, "send_back", expect=422)  # say why
    journey.decide(task, "send_back", "Leave balance is wrong")
    back = journey.task(run_id)
    assert back.assignee_role == "hr_ops" and "sign_off" not in back.options
    journey.decide(back, "ask_again", "Leave corrected")
    _sign(journey, run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED


@pytest.mark.parametrize(
    ("system", "owner", "title"),
    [
        ("account", "it_ops", "No work account found for this leaver"),
        ("card", "admin_ops", "No access card found for this leaver"),
        ("laptop", "it_ops", "No laptop found for this leaver"),
        ("payroll", "finance_ops", "No payroll record found for this leaver"),
    ],
)
def test_a_missing_record_is_a_task_and_never_taken_as_done(
    journey: Journey, system: str, owner: str, title: str
) -> None:
    joined = journey.joined()
    code = _code(journey, joined)
    journey.tamper(system, code)  # the record is gone from that system
    run_id = journey.leaving(code)
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert (task.assignee_role, shown["title"]) == (owner, title)
    assert shown["sla_due_at"] and "Ira Menon" in shown["context_packet"]["facts"]["Employee"]
    assert journey.run(run_id).status is m.RunStatus.WAITING
    assert not any("relieving" in body.lower() for body in journey.messages("ira.menon"))
    journey.decide(task, "record_exception", expect=422)
    journey.decide(task, "record_exception", "Checked by hand, there never was one")
    _sign(journey, run_id)
    assert journey.evaluate(run_id).outcome == "verified_with_exceptions"


def test_a_laptop_still_out_does_not_hold_up_the_exit_but_stays_open(journey: Journey) -> None:
    joined = journey.joined()
    code = _code(journey, joined)
    journey.tamper("laptop", code)
    run_id = journey.leaving(code)
    journey.decide(journey.task(run_id), "defer", "Courier next week")
    _sign(journey, run_id)
    assert journey.employee(joined).state is m.EmployeeState.EXITED
    (case,) = journey.runs("asset_recovery")
    task = journey.task(case.id)
    assert (case.status, task.assignee_role) == (m.RunStatus.WAITING, "it_ops")
    assert task.sla_due_at is not None
    assert journey.evaluate(run_id).outcome == "verified_with_exceptions"
    journey.decide(task, "written_off", "Lost by the courier")
    assert journey.run(case.id).status is m.RunStatus.COMPLETED


def test_no_manager_means_hr_names_one(journey: Journey) -> None:
    with journey.session() as s:
        top = s.scalars(select(m.Employee).where(m.Employee.manager_id.is_(None))).first()
    assert top is not None
    run_id = uuid.UUID(journey.resign(str(top.employee_code))["run_ids"][0])
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert shown["title"] == "No manager can accept this resignation"
    (pick,) = shown["context_packet"]["inputs"]
    value = pick["choices"][0]["value"]
    journey.decide(task, "choose_another", "Their peer covers", output={"value": value})
    assert journey.task(run_id).action == "employment.resignation.accept"


def test_leaving_closes_the_probation_review(journey: Journey) -> None:
    code = _code(journey, journey.joined())
    (probation,) = journey.runs("onboarding_probation")
    run_id = journey.leaving(code)
    _sign(journey, run_id)
    journey.settle(2)
    assert journey.run(probation.id).status is m.RunStatus.CANCELLED
    assert journey.tasks(probation.id) == []


def test_a_restart_before_an_exit_keeps_every_record(journey: Journey) -> None:
    code = _code(journey, journey.joined())
    run_id = uuid.UUID(journey.resign(code)["run_ids"][0])
    journey.start_systems()
    journey.start_relay("w2")
    journey.decide(journey.task(run_id), "accept")
    journey.clock.advance(days=200)
    journey.settle()
    assert journey.external(code) == GONE


def test_a_resignation_nobody_accepts_is_chased(journey: Journey) -> None:
    run_id = uuid.UUID(journey.resign("TBO1019")["run_ids"][0])
    journey.clock.advance(days=30)
    journey.settle()
    assert len(journey.tasks(run_id)) == 2  # the manager's, and the one to chase them
    chase = next(t for t in journey.tasks(run_id) if t.action == "sla.escalation")
    assert "accept" not in chase.options and "override" not in chase.options
