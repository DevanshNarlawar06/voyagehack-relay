"""Finding talent end to end: application, score, people deciding, offer, onboarding, deletion."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from mocks.app import MockSettings, create_app
from relay.api.ratelimit import login_limiter
from relay.bootstrap import build_engine, in_process_api, start_applicant_sweep
from relay.connectors.http import load_connectors
from relay.core.audit.verifier import verify_chain
from relay.core.engine.engine import Engine
from relay.db import models as m
from relay.seeding.generate import read
from relay.seeding.hiring import load_hiring
from relay.seeding.load import OFFER_APPROVER_EMAIL, load
from tests.simulation.harness import FakeClock, clean

pytestmark = pytest.mark.db

HR, ADMIN = "hr.ops@relay.test", "hr.admin@relay.test"
BOSS, OTHER = "manager@tbo-demo.test", "neha.singh@relay.test"
RESUME = """Address: 14 Lake Road, Pune
Phone: 90000 12345
Experience
Account manager, Northbay Supplies, 2020 to 2025
Managed 42 business accounts across five cities
Languages
Speaks Hindi and English"""
NEEDS = [
    {"text": "3+ years managing business accounts", "importance": "high", "must_have": True},
    {"text": "Speaks Hindi and English", "importance": "medium"},
    {"text": "CRM software", "importance": "low", "must_have": True},
]


@dataclass
class World:
    engine: Engine
    sessions: sessionmaker[Session]
    api: TestClient
    clock: FakeClock
    job: str = ""

    def login(self, email: str) -> TestClient:
        login_limiter.reset()
        token = self.api.post("/api/v1/auth/demo-login", json={"email": email}).json()["token"]
        return TestClient(self.api.app, headers={"Authorization": f"Bearer {token}"})

    def open_job(self, needs: list[dict[str, Any]] | None = None) -> httpx.Response:
        hr = self.login(HR)
        boss = next(
            u for u in hr.get("/api/v1/jobs/managers").json() if u["name"] == "Anita Pillai"
        )
        body = {
            "title": "Key Account Manager",
            "department": "Sales",
            "location": "Bengaluru",
            "manager_user_id": boss["id"],
            "requirements": NEEDS if needs is None else needs,
        }
        return hr.post("/api/v1/jobs", json=body)

    def apply(self, name: str, **changes: Any) -> httpx.Response:
        email = f"{name.lower().replace(' ', '.')}@applicant.test"
        data = {
            "full_name": name,
            "email": email,
            "consent": "true",
            "resume_text": f"{name}\n{RESUME}",
        }
        return self.login(HR).post(f"/api/v1/jobs/{self.job}/applications", data=data | changes)

    def scored(self, name: str) -> str:
        response = self.apply(name)
        assert response.status_code == 201, response.text
        self.engine.run_until_idle()
        return str(response.json()["ref"])

    def page(self, ref: str, email: str = HR) -> dict[str, Any]:
        found: dict[str, Any] = self.login(email).get(f"/api/v1/applications/{ref}").json()
        return found

    def decide(self, ref: str, email: str, option: str, **body: Any) -> httpx.Response:
        task = self.page(ref, email)["open_task_id"]
        assert task, f"{email} has nothing to decide"
        response = self.login(email).post(
            f"/api/v1/tasks/{task}/decide", json={"option": option, "reason": ""} | body
        )
        self.engine.run_until_idle()
        return response

    def to_final(self, name: str) -> str:
        ref = self.scored(name)
        assert self.decide(ref, HR, "shortlist").status_code == 200
        notes = {"notes": "Clear and calm.", "recommendation": "yes"}
        assert self.decide(ref, BOSS, "send_notes", output=notes).status_code == 200
        return ref


@pytest.fixture(scope="module")
def world(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    sa = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        load(s, read())
        s.add(m.User(email=BOSS, display_name="Anita Pillai", roles=["manager"]))
    transport = httpx.ASGITransport(app=create_app(MockSettings(slow_seconds=0, timeout_seconds=0)))
    clock = FakeClock()
    engine = build_engine(sessions, connectors=load_connectors(transport=transport), clock=clock)
    api = in_process_api(engine, sessions, Path(tmp_path_factory.mktemp("uploads")))
    made = World(engine, sessions, api, clock)
    made.job = made.open_job().json()["ref"]
    yield made
    sa.dispose()


def test_a_resume_is_read_and_scored_with_its_proof(world: World) -> None:
    ref = world.scored("Ishaan Kulkarni")
    page = world.page(ref)
    assert page["stage"] == "shortlist"
    assert page["score"] == 83  # (3 + 2 + 0) of 6
    assert page["not_shown"] == ["CRM software"]
    assert [(p["level"], p["quote"]) for p in page["proof"]] == [
        ("clear", "Managed 42 business accounts across five cities"),
        ("clear", "Speaks Hindi and English"),
        ("none", None),
    ]
    steps = {s["id"]: s for s in page["steps"]}
    assert steps["read_resume"]["agent"] == "folio"
    assert steps["read_resume"]["sees"] == ["Resume with personal details hidden"]
    assert steps["compare"]["agent"] == "gauge" and steps["compare"]["status"] == "SUCCEEDED"


def test_a_low_score_still_waits_for_a_person(world: World) -> None:
    ref = world.apply("Sneha Pawar", resume_text="Store supervisor. " * 8).json()["ref"]
    world.engine.run_until_idle()
    page = world.page(ref)
    assert (page["score"], page["stage"]) == (0, "shortlist")
    assert page["open_task_id"]


def test_what_the_agents_were_given_names_nobody(world: World) -> None:
    name = "Quentin Zephyrson"
    ref = world.scored(name)
    with world.sessions() as s:
        run = s.scalars(select(m.WorkflowRun).where(m.WorkflowRun.subject_id == ref)).one()
        rows = s.execute(
            text("SELECT masked_text FROM model_payloads WHERE run_id = :r"), {"r": run.id}
        )
        seen = " ".join(rows.scalars())
        stored = str(run.context["ctx"])
    assert "Managed 42 business accounts" in seen
    for secret in ("Quentin", "Zephyrson", "Lake Road", "12345"):
        assert secret not in seen
    # The resume, the facts and the address to write to are sealed in the run.
    assert "42 business accounts" not in stored and "applicant.test" not in stored


def test_the_manager_writes_notes_before_seeing_the_score(world: World) -> None:
    ref = world.scored("Tanvi Shetty")
    assert world.decide(ref, HR, "shortlist", reason="Strong accounts work").status_code == 200
    before = world.page(ref, BOSS)
    assert (
        before["stage"] == "interview" and before["interview"] == "Wednesday 11 November, 11:00 am"
    )
    assert before["score"] is None and before["score_hidden"] and before["proof"] == []
    assert before["not_shown"] == [] and before["decisions"][0]["reason"] is None
    listed = world.login(BOSS).get("/api/v1/applications").json()
    assert next(a for a in listed if a["ref"] == ref)["score"] is None
    tasks = world.login(BOSS).get("/api/v1/tasks").json()
    task = next(t for t in tasks if t["id"] == before["open_task_id"])
    assert "score" not in str(task).lower()

    assert world.decide(ref, BOSS, "send_notes").status_code == 422  # notes are required
    notes = {"notes": "Good listener.", "recommendation": "not_sure"}
    assert world.decide(ref, BOSS, "send_notes", output=notes).status_code == 200
    after = world.page(ref, BOSS)
    assert (after["score"], after["stage"]) == (83, "final_choice")
    assert after["decisions"][1]["notes"] == "Good listener."


def test_a_no_needs_a_reason_and_sends_a_kind_reply_without_it(world: World) -> None:
    ref = world.scored("Farhan Qureshi")
    assert world.decide(ref, HR, "reject").status_code >= 400
    assert world.decide(ref, HR, "reject", reason="No CRM work").status_code == 200
    page = world.page(ref)
    assert page["stage"] == "declined" and page["open_task_id"] is None
    steps = {s["id"]: s["status"] for s in page["steps"]}
    assert steps["send_decline"] == "SUCCEEDED" and steps["send_invite"] == "SKIPPED"
    with world.sessions() as s:
        run = s.get_one(m.WorkflowRun, page["run_id"])
        assert run.status is m.RunStatus.COMPLETED
        assert "CRM" not in run.context["ctx"]["decline"]["body"]


def test_only_the_named_manager_makes_the_final_choice(world: World) -> None:
    ref = world.to_final("Leah Dsouza")
    task = world.page(ref, BOSS)["open_task_id"]
    for email in (HR, ADMIN, OTHER):
        answer = world.login(email).post(
            f"/api/v1/tasks/{task}/decide", json={"option": "choose", "reason": ""}
        )
        assert answer.status_code == 403, email
    assert world.login(OTHER).get(f"/api/v1/applications/{ref}").status_code == 404
    assert world.login(OTHER).get("/api/v1/applications").json() == []


def test_people_are_found_by_name_job_or_words_in_their_resume(world: World) -> None:
    ref = world.apply(
        "Zubin Contractor", resume_text="Built a rowing machine catalogue for Harbour Sports. " * 3
    ).json()["ref"]

    def found(q: str, email: str = HR) -> list[str]:
        rows = world.login(email).get("/api/v1/applications", params={"q": q}).json()
        return [row["ref"] for row in rows]

    for q in ("zubin", "account contractor", "ROWING harbour"):
        assert found(q) == [ref], q
    assert found("rowing astronaut") == []
    assert found("rowing", OTHER) == []  # not their job
    page = world.page(ref)
    assert page["resume_seen"] == page["resume"].strip()


def test_the_agents_page_counts_real_steps(world: World) -> None:
    world.scored("Agent Watcher")
    rows = {a["agent"]: a for a in world.login(HR).get("/api/v1/agents/activity").json()}
    assert list(rows) == ["folio", "gauge", "quill", "dispatch", "tempo"]
    with world.sessions() as s:
        read = s.scalars(
            select(m.StepRun).where(
                m.StepRun.step_id == "read_resume", m.StepRun.status == m.StepStatus.SUCCEEDED
            )
        ).all()
    assert rows["folio"]["done"] == len(read) and rows["folio"]["last"] == "Read the resume"
    assert world.login(BOSS).get("/api/v1/agents/activity").status_code == 403


def _hire(world: World, ref: str) -> httpx.Response:
    hr = world.login(HR)
    manager = hr.get("/api/v1/hires/managers").json()[0]["employee_code"]
    body = {
        "full_name": "Someone Else",
        "personal_email": "else@applicant.test",
        "role_title": "Key Account Manager",
        "grade": "G3",
        "manager_code": manager,
        "joining_date": "2026-12-01",
        "annual_ctc_inr": 1234567,
        "application_ref": ref,
    }
    return hr.post("/api/v1/hires", json=body)


def test_a_chosen_applicant_goes_through_the_offer_into_onboarding(world: World) -> None:
    ref = world.to_final("Arnav Iyer")
    assert _hire(world, ref).status_code == 409  # the manager has not said yes
    assert world.decide(ref, BOSS, "choose").status_code == 200
    assert world.page(ref)["stage"] == "offer"
    made = _hire(world, ref)
    assert made.status_code == 201, made.text
    assert made.json()["full_name"] == "Arnav Iyer"  # the applicant, whatever the form said
    assert _hire(world, ref).status_code == 409
    world.engine.run_until_idle()
    page = world.page(ref)
    hire = made.json()["candidate_ref"]
    assert (page["stage"], page["hire_ref"]) == ("offer_sent", hire)

    start = f"/api/v1/hires/{hire}/onboarding"
    assert world.login(HR).post(start).status_code == 409  # still needs the offer approver
    with world.sessions() as s:
        tasks = s.scalars(select(m.HumanTask).where(m.HumanTask.action == "hiring.offer.approve"))
        task = next(t for t in tasks if t.context_packet.get("candidate_ref") == hire)
        run = s.get_one(m.WorkflowRun, page["run_id"])
        assert run.status is m.RunStatus.COMPLETED and "1234567" not in str(run.context)
    approve = {"option": "approve", "reason": ""}
    approver = world.login(OFFER_APPROVER_EMAIL)
    assert approver.post(f"/api/v1/tasks/{task.id}/decide", json=approve).status_code == 200
    assert world.login(HR).post(start).status_code == 201


def test_bad_jobs_and_applications_are_refused(world: World) -> None:
    unfair = world.open_job([{"text": "Young and unmarried", "importance": "high"}])
    assert unfair.status_code == 422 and "not the person" in unfair.json()["detail"]
    assert world.open_job([]).status_code == 422
    assert "agree" in world.apply("No Consent", consent="false").json()["detail"]
    assert "too little text" in world.apply("Short Resume", resume_text="Hi").json()["detail"]
    assert world.apply("Twice Applied").status_code == 201
    assert "already applied" in world.apply("Twice Applied").json()["detail"]
    url = f"/api/v1/jobs/{world.job}/applications"
    data = {"full_name": "Scan Only", "email": "s@applicant.test", "consent": "true"}
    photo = {"resume": ("cv.png", b"\x89PNG\r\n\x1a\nxx", "image/png")}
    assert "PDF" in world.login(HR).post(url, data=data, files=photo).json()["detail"]
    assert world.login(BOSS).post(url, data=data).status_code == 403


def test_a_declined_applicants_data_is_deleted_after_180_days(world: World) -> None:
    name = "Wilhelmina Oxenford"
    ref = world.scored(name)
    kept = world.scored("Kept Applicant")
    assert world.decide(ref, HR, "reject", reason="Oxenford has no CRM work").status_code == 200
    assert world.page(ref)["decisions"][0]["reason"] == "the applicant has no CRM work"
    run_id = world.page(ref)["run_id"]

    start_applicant_sweep(world.engine, "2027-05-08")  # day 180
    world.engine.run_until_idle()
    assert world.page(ref)["name"] == name
    start_applicant_sweep(world.engine, "2027-05-09")
    world.engine.run_until_idle()

    page = world.page(ref)
    assert (page["name"], page["resume"], page["score"]) == ("Deleted applicant", None, None)
    assert ref not in [a["ref"] for a in world.login(HR).get("/api/v1/applications").json()]
    assert world.page(kept)["name"] == "Kept Applicant"
    with world.sessions() as s:
        for table in (
            "persons", "applications", "workflow_runs", "step_runs", "human_tasks",
            "idempotency_ledger", "model_payloads", "audit_events",
        ):  # fmt: skip
            rows = s.execute(text(f"SELECT to_jsonb(t)::text FROM {table} t")).scalars()
            assert not any("Oxenford" in row for row in rows), table
        assert s.get_one(m.WorkflowRun, run_id).status is m.RunStatus.COMPLETED
        assert verify_chain(s).ok


def test_the_sample_applicants_load_once_and_all_reach_a_person(world: World) -> None:
    assert load_hiring(world.engine, world.sessions) == 10
    assert load_hiring(world.engine, world.sessions) == 0
    world.engine.run_until_idle()
    jobs = world.login(HR).get("/api/v1/jobs").json()
    seeded = [j for j in jobs if j["applicants"] and j["ref"] != world.job]
    assert sum(j["stages"]["shortlist"] for j in seeded) == 10
    people = world.login(HR).get("/api/v1/applications").json()
    scores = {p["name"]: p["score"] for p in people if p["job_ref"] != world.job}
    assert scores["Ishaan Kulkarni"] > scores["Sneha Pawar"]
    assert scores["Harpreet Bedi"] > scores["Rhea Thomas"]
