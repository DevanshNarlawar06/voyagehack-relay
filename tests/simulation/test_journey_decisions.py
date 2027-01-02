"""A decision does what it says, once, or stays open with someone who has to do it."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from relay.db import models as m
from relay.rules.retention import PURGED
from tests.simulation.journey import ADMIN, HR, Journey

pytestmark = pytest.mark.db
NEHA = "neha.singh@relay.test"


def _review(j: Journey) -> tuple[uuid.UUID, uuid.UUID]:
    """A joiner and their probation review, due now."""
    joined = j.joined()
    (run,) = j.runs("onboarding_probation")
    j.clock.advance(days=220)
    j.settle(2)
    return joined, run.id


def test_confirming_probation_is_recorded_and_told(journey: Journey) -> None:
    joined, run_id = _review(journey)
    shown = journey.shown(journey.task(run_id))
    assert shown["title"] == "Decide on this probation" and "Ira Menon" in str(shown["subject"])
    journey.decide(journey.task(run_id), "confirm")
    journey.settle(1)
    assert journey.employee(joined).probation_confirmed_on is not None
    assert "probation" in journey.messages("ira.menon")[-1].lower()
    assert journey.evaluate(run_id).outcome == "verified"


def test_extending_probation_moves_the_date_and_asks_again(journey: Journey) -> None:
    joined, run_id = _review(journey)
    task = journey.task(run_id)
    until = (journey.clock.now.date() + timedelta(days=60)).isoformat()
    journey.decide(task, "extend", "More time", expect=422)  # until when?
    journey.decide(task, "extend", "More time", output={"extend_until": until})
    journey.settle(1)
    employee = journey.employee(joined)
    assert employee.probation_end is not None and employee.probation_end.isoformat() == until
    assert employee.probation_confirmed_on is None
    first, second = journey.runs("onboarding_probation")
    assert second.parent_run_id == first.id and second.status is m.RunStatus.WAITING
    journey.clock.advance(days=61)
    journey.settle(1)
    journey.decide(journey.task(second.id), "confirm")
    assert journey.employee(joined).probation_confirmed_on is not None


def test_a_referral_reaches_hr_and_comes_back(journey: Journey) -> None:
    joined, run_id = _review(journey)
    journey.decide(journey.task(run_id), "refer_to_hr", "Attendance")
    hr = journey.task(run_id)
    assert hr.assignee_role == "hr_ops" and "confirm" not in hr.options
    assert journey.employee(joined).probation_confirmed_on is None
    journey.decide(hr, "return_to_manager", "Talked it through")
    back = journey.task(run_id)
    assert back.action == "employment.probation.confirm" and back.assignee_role == "manager"
    journey.decide(back, "confirm")
    assert journey.employee(joined).probation_confirmed_on is not None


def test_a_decision_counts_once(journey: Journey) -> None:
    _, run_id = _review(journey)
    task = journey.task(run_id)
    journey.decide(task, "confirm")
    told = len(journey.messages("ira.menon"))
    journey.decide(task, "confirm", expect=409)
    journey.settle(2)
    assert len(journey.messages("ira.menon")) == told


def _ask(j: Journey, kind: str, **body: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """A request by Neha: its id and its run."""
    made = j.login(NEHA).post("/api/v1/data-requests", json={"type": kind, **body})
    assert made.status_code in (200, 201), made.text
    j.engine.run_until_idle()
    return uuid.UUID(made.json()["id"]), uuid.UUID(made.json()["run_id"])


def _request(j: Journey, request_id: uuid.UUID) -> m.DataRequest:
    with j.session() as s:
        return s.get_one(m.DataRequest, request_id)


def _neha(j: Journey) -> m.Person:
    with j.session() as s:
        user = s.scalars(select(m.User).where(m.User.email == NEHA)).one()
        return s.get_one(m.Person, user.person_id)


def test_an_approved_correction_changes_the_record(journey: Journey) -> None:
    request_id, run_id = _ask(journey, "correction", field="phone", new_value="9811122233")
    before = _neha(journey).phone
    task = journey.task(run_id)
    assert journey.shown(task)["subject"] == "Neha Singh"  # a name, not an id
    packet = journey.shown(task)["context_packet"]
    assert "policy checks" not in packet["summary"] and "In their words" not in packet["facts"]
    assert "9811122233" not in str(journey.shown(task))  # shown on request, and that is recorded
    assert "9811122233" in str(journey.login(HR).post(f"/api/v1/tasks/{task.id}/reveal").json())
    journey.decide(task, "approve", "Seen the bill")
    journey.settle(1)
    assert _neha(journey).phone == "9811122233" != before
    assert _request(journey, request_id).status == "completed"
    assert journey.evaluate(run_id).outcome == "verified"


def test_a_rejected_correction_changes_nothing(journey: Journey) -> None:
    request_id, run_id = _ask(journey, "correction", field="phone", new_value="9811122233")
    before = _neha(journey).phone
    journey.decide(journey.task(run_id), "reject", expect=422)
    journey.decide(journey.task(run_id), "reject", "No proof")
    assert _neha(journey).phone == before
    assert _request(journey, request_id).status == "rejected"


def test_an_erasure_says_what_it_erased_and_what_it_kept(journey: Journey) -> None:
    request_id, run_id = _ask(journey, "erasure", details="please erase")
    task = journey.task(run_id)
    assert journey.shown(task)["context_packet"]["facts"]["Would be kept"]
    journey.decide(task, "erase", "Checked the rules")
    journey.settle(1)
    while open_tasks := journey.tasks(run_id):  # another system that Relay can't erase in
        assert _request(journey, request_id).status == "in_progress"
        assert open_tasks[0].assignee_role == "hr_ops"
        journey.decide(open_tasks[0], "done", "Erased there by hand")
    row = _request(journey, request_id)
    assert row.status == "partly_completed" and row.result["kept"]  # they still work here
    with journey.session() as s:
        left = s.scalars(
            select(m.Document).where(
                m.Document.person_id == row.person_id, m.Document.storage_ref != PURGED
            )
        ).all()
        assert s.scalar(select(m.AuditEvent.id).limit(1)) is not None
    assert {"what", "why"} <= set(row.result["kept"][0]) or left
    assert (
        "kept" in journey.messages(NEHA)[-1].lower() or "keep" in journey.messages(NEHA)[-1].lower()
    )
    assert journey.evaluate(run_id).outcome == "verified" and journey.intact()


def test_what_cannot_be_done_is_not_called_done(journey: Journey) -> None:
    request_id, run_id = _ask(journey, "correction", details="My desk address is wrong")
    journey.decide(journey.task(run_id), "approve", "Agreed")
    assert _request(journey, request_id).status == "in_progress"
    journey.decide(journey.task(run_id, "data_request.finish"), "not_done", "We hold no address")
    journey.settle(1)
    assert _request(journey, request_id).status != "completed"


def test_offers_need_a_reason_to_refuse_and_stay_refused(journey: Journey) -> None:
    hr = journey.login(HR)
    body = {
        "full_name": "Ira Menon",
        "personal_email": "ira@relay.test",
        "role_title": "Analyst",
        "grade": "G2",
        "manager_code": hr.get("/api/v1/hires/managers").json()[0]["employee_code"],
        "joining_date": "2026-12-01",
        "annual_ctc_inr": 900000,
    }
    ref = hr.post("/api/v1/hires", json=body).json()["candidate_ref"]
    task = next(t for t in journey.tasks() if t.context_packet.get("candidate_ref") == ref)
    journey.decide(task, "approve", by=HR, expect=403)
    journey.decide(task, "reject", expect=422)
    journey.decide(task, "reject", "Over budget")
    assert hr.post(f"/api/v1/hires/{ref}/onboarding").status_code in (403, 409, 422)
    assert hr.post("/api/v1/hires", json=body).status_code == 201  # a new offer can be made


def test_a_confidential_complaint_names_nobody_in_the_queue(journey: Journey) -> None:
    said = {"text": "Meera Kulkarni shouts at me every day", "confidential": True}
    journey.login(NEHA).post("/api/v1/chat", json=said)
    for email in (HR, ADMIN, "posh.committee@relay.test", "ic.member@relay.test"):
        if journey.api.post("/api/v1/auth/demo-login", json={"email": email}).status_code == 200:
            shown = journey.login(email).get("/api/v1/tasks").text
            assert "Meera" not in shown and "Neha" not in shown and "neha.singh" not in shown


def test_people_outside_a_task_cannot_see_or_decide_it(journey: Journey) -> None:
    run_id = uuid.UUID(journey.resign("TBO1019")["run_ids"][0])
    task = journey.task(run_id)
    for email in (NEHA, HR, ADMIN):
        if email == journey.email_for(task):
            continue
        client = journey.login(email)
        assert str(task.id) not in client.get("/api/v1/tasks").text
        assert client.post(f"/api/v1/tasks/{task.id}/reveal").status_code in (403, 404)
        journey.decide(task, "accept", by=email, expect=403)


def test_a_person_opens_their_own_copy_and_nobody_elses(journey: Journey) -> None:
    request_id, _ = _ask(journey, "access")
    url = f"/api/v1/data-requests/{request_id}/export"
    mine = journey.login("neha.singh@relay.test").get(url)
    assert mine.status_code == 200 and mine.json()["person"]["full_name"] == "Neha Singh"
    assert journey.login("meera.kulkarni@relay.test").get(url).status_code == 403
    (opened,) = journey.audit("data_request.export.open")
    assert opened.data["own"] is True


def test_refusing_an_erasure_needs_a_reason(journey: Journey) -> None:
    request_id, run_id = _ask(journey, "erasure", details="Please erase it")
    task = journey.task(run_id)
    refuse = next(
        c for c in journey.shown(task)["context_packet"]["choices"] if c["option"] != "erase"
    )
    assert refuse["needs_reason"]
    admin = journey.login(journey.email_for(task))
    silent = admin.post(
        f"/api/v1/tasks/{task.id}/decide", json={"option": "refuse_retention", "reason": " "}
    )
    assert silent.status_code == 422
    journey.decide(task, "refuse_retention", "Still employed")
    journey.settle(1)
    assert _request(journey, request_id).status == "rejected"


def test_a_task_explains_itself_without_the_engines_own_words(journey: Journey) -> None:
    run_id = uuid.UUID(journey.resign("TBO1019")["run_ids"][0])
    packet = journey.shown(journey.task(run_id))["context_packet"]
    assert "reserved decision" not in packet["summary"] and packet["summary"] == packet["help"]
    assert packet["facts"]["Asked to buy out the notice"] == "No"
    joining = journey.onboard("Ira Menon")
    journey.upload(joining, {"pan": journey.cards("Ira Menon")["pan"]})
    packet = journey.shown(journey.task(joining))["context_packet"]
    assert packet["summary"].startswith("The joiner has not given everything needed: ")
    assert packet["likely_cause"] is None  # Relay knows the cause, so it does not guess one
