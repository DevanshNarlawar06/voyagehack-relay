"""Joining: one onboarding per offer, a way out of every stop, and nothing finished too early."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, text

from relay.api.uploads import issue_link
from relay.bootstrap import build_engine
from relay.connectors.http import load_connectors
from relay.db import models as m
from tests.simulation.journey import FINANCE, HR, Journey

pytestmark = pytest.mark.db
READY = {
    "account": ["active"],
    "laptop": ["active"],
    "card": ["active"],
    "payroll": ["active"],
    "pf": ["active"],
}


def _trigger(j: Journey, run_id: uuid.UUID) -> dict[str, object]:
    return dict(j.run(run_id).context["trigger"])


# ------------------------------------------------ the normal path


def test_a_clean_joiner_is_set_up_once_everywhere_and_verified(journey: Journey) -> None:
    run_id = journey.joined()
    employee = journey.employee(run_id)
    assert employee.state is m.EmployeeState.ACTIVE
    code = str(employee.employee_code)
    assert journey.external(code) == READY
    assert journey.records("payroll", code)[0]["ctc_inr"] == 987654
    person = journey.person(run_id)
    assert all((person.pan, person.bank_account, person.ifsc, person.aadhaar_last4, person.dob))
    row = journey.evaluate(run_id)
    assert (row.verdict, row.outcome) == (m.EvaluationVerdict.PASS, "verified")
    assert journey.intact() and journey.tasks(run_id) == []


# ------------------------------------------------ duplicates


def test_the_same_offer_never_starts_two_onboardings(journey: Journey) -> None:
    ref = journey.offer()
    run_id = journey.start_onboarding(ref)
    hr = journey.login(HR)
    assert hr.post(f"/api/v1/hires/{ref}/onboarding").status_code == 409
    event = {
        "event": "candidate.offer_accepted",
        "subject_id": ref,
        "payload": _trigger(journey, run_id),
    }
    again = hr.post("/api/v1/events", json=event).json()
    assert again["run_ids"] == again["existing"] == [str(run_id)]  # the one already there
    journey.upload(run_id, journey.cards())
    journey.accept_policies(run_id)
    # The same event after the run has finished is still the same offer.
    late = hr.post("/api/v1/events", json=event).json()
    journey.settle()
    assert late["existing"] == [str(run_id)] and len(journey.runs("onboarding")) == 1
    assert journey.external(str(journey.employee(run_id).employee_code)) == READY
    prevented = journey.audit("run.duplicate_prevented")
    assert len(prevented) >= 2 and all(e.run_id == run_id for e in prevented)


def test_one_person_cannot_have_two_open_offers(journey: Journey) -> None:
    ref = journey.offer()
    hr = journey.login(HR)
    body = {
        "full_name": "ira  menon",
        "personal_email": "Ira.Menon@relay.test",
        "role_title": "Analyst",
        "grade": "G3",
        "manager_code": hr.get("/api/v1/hires/managers").json()[0]["employee_code"],
        "joining_date": "2026-12-05",
        "annual_ctc_inr": 700000,
    }
    second = hr.post("/api/v1/hires", json=body)
    assert second.status_code == 409 and ref in second.json()["detail"]
    other = hr.post("/api/v1/hires", json=body | {"full_name": "Ila Menon"})  # a shared mailbox
    assert other.status_code == 201
    journey.start_onboarding(ref)
    assert hr.post("/api/v1/hires", json=body).status_code == 409


def test_an_event_delivered_at_once_by_many_starts_one_run(journey: Journey) -> None:
    def deliver(n: int) -> tuple[uuid.UUID, int]:
        answer = journey.engine.receive_event(
            "employment.resignation.submitted",
            {
                "employee_code": "TBO1019",
                "resignation_date": "2026-11-09",
                "requested_last_day": "2026-12-20",
                "reason": "x",
                "buyout_requested": False,
                "subject_label": "TBO1019",
            },
            actor=f"test:{n}",
            subject_id="TBO1019",
        )
        return answer.run_ids[0], len(answer.existing)

    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(deliver, range(8)))
    assert len({run for run, _ in answers}) == 1 and sum(old for _, old in answers) == 7
    assert len(journey.runs("exit")) == 1


def test_an_event_id_is_used_once_and_never_for_something_else(journey: Journey) -> None:
    first = journey.resign("TBO1019", event_id="hrms-42")
    again = journey.resign("TBO1019", event_id="hrms-42")
    assert len(first["run_ids"]) == 1 and first["existing"] == []
    assert again["existing"] == first["run_ids"]
    other = journey.login(HR).post(
        "/api/v1/events",
        json={
            "event": "employment.resignation.submitted",
            "event_id": "hrms-42",
            "subject_id": "TBO1020",
            "payload": {"employee_code": "TBO1020"},
        },
    )
    assert other.status_code == 409


def test_a_worker_killed_after_the_order_does_not_order_twice(journey: Journey) -> None:
    run_id = journey.onboard()
    assets = journey.engine.deps.connectors["assets"]
    real = assets.call

    async def dies(op: str, payload: dict[str, object], *, idempotency_key: str) -> object:
        answer = await real(op, payload, idempotency_key=idempotency_key)
        if op == "allocate_laptop":
            raise KeyboardInterrupt
        return answer

    assets.call = dies  # type: ignore[method-assign,assignment]
    with pytest.raises(KeyboardInterrupt):
        journey.upload(run_id, journey.cards())
    journey.start_systems()  # everything restarts, not only the worker
    journey.start_relay("w2")
    journey.clock.advance(minutes=30)
    journey.settle()
    journey.accept_policies(run_id)
    assert journey.external(str(journey.employee(run_id).employee_code)) == READY
    assert journey.evaluate(run_id).outcome == "verified"


def test_a_late_worker_cannot_fail_a_step_another_has_taken(journey: Journey) -> None:
    from relay.core.errors import TransientError

    ref = journey.offer()
    first = journey.engine
    second = build_engine(
        journey.sessions,
        connectors=load_connectors(transport=journey.transport),
        clock=journey.clock,
        worker_id="w2",
        register=False,
    )
    journey.login(HR).post(f"/api/v1/hires/{ref}/onboarding")
    (taken,) = first._lease(1)
    journey.clock.advance(minutes=30)
    second._reap()
    assert second._lease(1) == [taken]
    first._reload_and_fail(taken, TransientError("too late"))
    with journey.session() as s:
        step = s.get_one(m.StepRun, taken)
        assert (step.status, step.lease_owner) == (m.StepStatus.RUNNING, "w2")


def test_an_onboarding_that_was_stopped_can_start_again_without_repeating_anything(
    journey: Journey,
) -> None:
    ref = journey.offer(grade="G5")
    run_id = journey.start_onboarding(ref)
    journey.upload(run_id, journey.cards())
    journey.decide(journey.task(run_id, "assets.laptop.allocate"), "reject", "Too costly")
    code = str(journey.employee(run_id).employee_code)
    journey.decide(journey.task(run_id), "fail", "Hiring is paused")
    assert journey.run(run_id).status is m.RunStatus.FAILED
    follow_up = journey.task(run_id, "run.follow_up")  # never left with nobody
    assert follow_up.assignee_role == "hr_ops" and follow_up.sla_due_at is not None
    journey.decide(follow_up, "close", "Starting again")
    second = journey.start_onboarding(ref)
    journey.upload(second, journey.cards())
    assert journey.employee(second).employee_code == code
    found = journey.external(code)
    assert [len(found[k]) for k in ("account", "card", "payroll", "pf")] == [1, 1, 1, 1]


def test_someone_who_left_can_be_hired_again(journey: Journey) -> None:
    first = journey.joined()
    code = str(journey.employee(first).employee_code)
    exit_id = journey.leaving(code)
    journey.decide(journey.task(exit_id, "payroll.fnf.signoff"), "sign_off")
    assert journey.employee(first).state is m.EmployeeState.EXITED
    joining = journey.clock.now.date().replace(year=journey.clock.now.year + 1).isoformat()
    second = journey.onboard(joining_date=joining)
    journey.upload(second, journey.cards(joining_date=joining))
    journey.accept_policies(second)
    again = journey.employee(second)
    assert again.state is m.EmployeeState.ACTIVE and again.employee_code != code
    assert again.person_id == journey.employee(first).person_id  # the same person, a new job
    assert journey.external(str(again.employee_code)) == READY


# ------------------------------------------------ every stop has a way out


def test_missing_documents_go_back_to_the_joiner_before_anything_is_set_up(
    journey: Journey,
) -> None:
    run_id = journey.onboard()
    cards = journey.cards()
    journey.upload(run_id, {"pan": cards["pan"]})
    assert journey.run(run_id).status is m.RunStatus.WAITING
    assert journey.employee(run_id).employee_code is None  # so no account, laptop or payroll
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert "Aadhaar card" in shown["context_packet"]["missing"]
    assert "Bank proof" in shown["context_packet"]["missing"]
    assert shown["sla_due_at"] and "Ira Menon" in str(shown["subject"])
    journey.decide(task, "ask_again", "Two are missing")
    status = journey.api.post(
        "/api/v1/documents/links/step", json={"token": journey.token(run_id)}
    ).json()
    assert status["step"] == "documents" and "Bank proof" in status["missing"]
    journey.upload(run_id, {k: v for k, v in cards.items() if k != "pan"})
    journey.accept_policies(run_id)
    assert journey.evaluate(run_id).outcome == "verified"


def test_refused_salary_consent_waits_for_the_joiner_and_is_never_overridden(
    journey: Journey,
) -> None:
    run_id = journey.onboard()
    journey.upload(run_id, journey.cards(), consents=["onboarding_verification"])
    task = journey.task(run_id)
    assert "override" not in task.options
    assert "Consent to set up their salary" in task.context_packet["missing"]
    journey.decide(task, "override", "Just do it", expect=422)
    journey.decide(task, "ask_again", "They need to agree")
    journey.upload(run_id, journey.cards())
    journey.accept_policies(run_id)
    assert journey.external(str(journey.employee(run_id).employee_code)) == READY


def test_a_refused_consent_cannot_be_passed_as_an_exception(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.upload(run_id, journey.cards(), consents=["onboarding_verification"])
    task = journey.task(run_id)
    assert task.options == ["ask_again", "fail"]
    journey.decide(task, "record_exception", "They will agree later", expect=422)
    journey.settle(8)
    assert journey.employee(run_id).employee_code is None


def test_unread_documents_are_never_called_verified(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.upload(run_id, {k: {} for k in journey.cards()}, readable=False)
    journey.decide(journey.task(run_id), "accept", "I looked at them")
    task = journey.task(run_id)  # nothing was read, so the details are still missing
    shown = journey.shown(task)
    assert "PAN number" in shown["context_packet"]["missing"]
    journey.decide(task, "override", "I read them", expect=422)  # cannot go on with nothing
    person = journey.cards()
    details = {
        "pan": person["pan"]["pan"],
        "bank_account": person["bank_proof"]["account"],
        "ifsc": person["bank_proof"]["ifsc"],
        "aadhaar_last4": person["aadhaar"]["aadhaar"][-4:],
        "dob": person["pan"]["dob"],
    }
    journey.decide(task, "override", "Typed from the cards", output=details)
    journey.accept_policies(run_id)
    with journey.session() as s:
        documents = s.scalars(
            select(m.Document).where(m.Document.person_id == journey.person(run_id).id)
        ).all()
        decided = [str(t.decision) for t in s.scalars(select(m.HumanTask)) if t.decision]
    checks = [d.validation for d in documents if d.validation]
    assert len(checks) >= 3 and {c["state"] for c in checks} == {"accepted"}
    assert all("verified_at" not in c for c in checks)
    assert details["pan"] not in " ".join(decided)  # only ever stored encrypted
    assert journey.person(run_id).pan == details["pan"]
    assert journey.evaluate(run_id).outcome == "verified"


def test_a_wrong_document_can_be_replaced(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.upload(run_id, journey.cards(pan_name="Ira Mehta"))
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert shown["title"] == "Check the joiner's details"
    assert "name on the PAN card" in shown["context_packet"]["facts"]["What does not match"]
    assert "Mehta" not in str(shown) and shown["context_packet"]["hidden_facts"]
    seen = journey.login(HR).post(f"/api/v1/tasks/{task.id}/reveal").json()
    assert "Mehta" in str(seen)
    (looked,) = journey.audit("task.details_shown")
    assert "Mehta" not in str(looked.data)
    journey.decide(task, "ask_again", "The PAN card is someone else's")
    journey.upload(run_id, journey.cards())
    journey.accept_policies(run_id)
    assert journey.evaluate(run_id).outcome == "verified"


def test_accepting_a_difference_still_saves_the_details(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.upload(run_id, journey.cards(pan_name="Ira Mehta"))
    journey.decide(journey.task(run_id), "override", "Maiden name, I checked")
    journey.accept_policies(run_id)
    person = journey.person(run_id)
    assert all((person.pan, person.bank_account, person.ifsc, person.aadhaar_last4))
    with journey.session() as s:
        documents = s.scalars(select(m.Document).where(m.Document.person_id == person.id)).all()
    assert "accepted" in {d.validation["state"] for d in documents if d.validation}


def test_a_refused_laptop_can_be_swapped_and_the_rest_goes_on(journey: Journey) -> None:
    run_id = journey.onboard(grade="G5")
    journey.upload(run_id, journey.cards())
    journey.decide(journey.task(run_id), "reject", "Too costly")
    code = str(journey.employee(run_id).employee_code)
    assert journey.external(code) == READY | {"laptop": []}
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert (task.assignee_role, shown["title"]) == ("it_ops", "This joiner has no laptop yet")
    (pick,) = shown["context_packet"]["inputs"]
    journey.decide(task, "choose_another", "A cheaper one", expect=422)  # which one?
    journey.decide(task, "choose_another", "x", output={"value": "made-up"}, expect=403)
    value = pick["choices"][0]["value"]
    journey.decide(task, "choose_another", "A cheaper one", output={"value": value})
    if open_tasks := journey.tasks(run_id):  # this one may be over the limit too
        journey.decide(open_tasks[0], "approve")
    journey.settle()
    assert [r["sku"] for r in journey.records("laptop", code)] == [value]
    journey.accept_policies(run_id)
    assert journey.evaluate(run_id).outcome == "verified"


def test_no_laptop_needed_is_an_exception_with_a_reason(journey: Journey) -> None:
    run_id = journey.onboard(grade="G5")
    journey.upload(run_id, journey.cards())
    journey.decide(journey.task(run_id), "reject", "Too costly")
    task = journey.task(run_id)
    journey.decide(task, "record_exception", expect=422)
    journey.decide(task, "record_exception", "Uses their own")
    journey.accept_policies(run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED
    assert journey.evaluate(run_id).outcome == "verified_with_exceptions"


def test_someone_with_one_name_can_join(journey: Journey) -> None:
    run_id = journey.onboard("Madhavan")
    journey.upload(run_id, journey.cards("Madhavan"))
    journey.accept_policies(run_id)
    assert journey.employee(run_id).state is m.EmployeeState.ACTIVE


def test_the_policies_come_with_a_link_that_still_works(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.clock.advance(hours=70)  # the first link is about to expire
    journey.upload(run_id, journey.cards())
    journey.clock.advance(hours=10)
    step = journey.api.post(
        "/api/v1/documents/links/step", json={"token": journey.token(run_id, "policy_invite")}
    ).json()
    assert step["step"] == "policies" and "posh" in step["policies"]
    journey.accept_policies(run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED


def test_hr_can_give_a_joiner_who_lost_their_link_a_new_one(journey: Journey) -> None:
    ref = journey.offer()
    hr = journey.login(HR)
    assert hr.post(f"/api/v1/hires/{ref}/link").status_code == 404  # nothing has started
    run_id = journey.start_onboarding(ref)
    assert journey.login(FINANCE).post(f"/api/v1/hires/{ref}/link").status_code == 403
    token = hr.post(f"/api/v1/hires/{ref}/link").json()["token"]
    step = journey.api.post("/api/v1/documents/links/step", json={"token": token}).json()
    assert step["step"] == "documents"
    (issued,) = journey.audit("documents.link.issued")
    assert issued.run_id == run_id and token not in str(issued.data)
    journey.engine.cancel_run(run_id, actor="human:test", reason="Withdrawn")
    assert hr.post(f"/api/v1/hires/{ref}/link").status_code == 409
    (row,) = [h for h in hr.get("/api/v1/hires").json() if h["candidate_ref"] == ref]
    assert row["stopped"]  # so the page offers to start it again


def test_a_joiner_who_never_answers_becomes_a_task(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.clock.advance(hours=80)
    journey.settle()
    task = journey.task(run_id)
    assert task.assignee_role == "hr_ops" and "ask_again" in task.options
    journey.decide(task, "ask_again", "They were travelling")
    journey.upload(run_id, journey.cards())
    journey.accept_policies(run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED


# ------------------------------------------------ systems that fail or disagree


def test_an_outage_is_owned_and_recovered_without_a_second_laptop(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.fault("assets", "503")
    journey.upload(run_id, journey.cards())
    journey.settle(20)
    task = journey.task(run_id)
    assert task.sla_due_at is not None
    journey.clear_faults()
    journey.decide(task, "retry", "It is back")
    journey.settle()
    journey.accept_policies(run_id)
    assert journey.external(str(journey.employee(run_id).employee_code)) == READY


def test_an_order_that_timed_out_after_it_was_made_is_found(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.fault("assets", "timeout_after_commit")
    journey.upload(run_id, journey.cards())
    journey.clear_faults()
    journey.settle(8)
    for task in journey.tasks(run_id):
        journey.decide(task, "retry", "Look again")
    journey.settle()
    journey.accept_policies(run_id)
    assert journey.external(str(journey.employee(run_id).employee_code)) == READY


def test_payroll_that_keeps_another_amount_stops_the_onboarding(journey: Journey) -> None:
    """The system said yes, but holds something else: a successful call is not a correct result."""
    run_id = journey.onboard()
    payroll = journey.engine.deps.connectors["payroll"]
    real = payroll.call

    async def keeps_another(op: str, payload: dict[str, object], *, idempotency_key: str) -> object:
        if op == "setup_employee":
            payload = {**payload, "ctc_inr": 123456}
        return await real(op, payload, idempotency_key=idempotency_key)

    payroll.call = keeps_another  # type: ignore[method-assign,assignment]
    journey.upload(run_id, journey.cards())
    journey.settle(8)
    payroll.call = real  # type: ignore[method-assign]
    task = journey.task(run_id)
    shown = journey.shown(task)
    assert (task.assignee_role, shown["title"]) == (
        "finance_ops",
        "Payroll is not set up correctly",
    )
    assert "987654" not in str(shown) and "123456" not in str(shown)
    code = str(journey.employee(run_id).employee_code)
    journey.decide(task, "retry", "Corrected?")  # nothing was corrected, so it stops again
    journey.settle(8)
    again = journey.task(run_id)
    journey.tamper("payroll", code, ctc_inr=987654)  # finance corrects it in payroll
    journey.decide(again, "retry", "Corrected now")
    journey.settle()
    journey.accept_policies(run_id)
    assert journey.external(code)["payroll"] == ["active"]
    assert journey.evaluate(run_id).outcome == "verified"


def test_a_restart_in_the_middle_loses_nothing(journey: Journey) -> None:
    run_id = journey.onboard()
    journey.start_systems()
    journey.start_relay("w2")
    journey.upload(run_id, journey.cards())
    code = str(journey.employee(run_id).employee_code)
    before = journey.external(code)
    journey.start_systems()
    journey.start_relay("w3")
    assert journey.external(code) == before == READY
    journey.accept_policies(run_id)
    assert journey.run(run_id).status is m.RunStatus.COMPLETED


def test_a_new_link_and_a_worker_never_wait_for_each_other(journey: Journey) -> None:
    """HR asks for a link while a worker moves the same run on. This was a deadlock."""
    run_id = journey.onboard()
    with journey.sessions() as hr, journey.sessions() as worker:
        run = hr.get_one(m.WorkflowRun, run_id)
        person = journey.person(run_id)
        issue_link(hr, person.id, run.id, journey.clock())
        hr.flush()  # saved, not committed: HR's request is still open
        worker.execute(text("SET LOCAL lock_timeout = '2s'"))
        mine = worker.get_one(m.WorkflowRun, run_id)
        wf = journey.engine.definitions.get(worker, mine.definition_name, mine.definition_version)
        journey.engine._advance(worker, mine, wf)
        worker.rollback()
        hr.rollback()
