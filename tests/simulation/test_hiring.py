"""New hires from the console: draft, approve, start. The approval can never be skipped."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from mocks.app import MockSettings, create_app
from relay.api.ratelimit import login_limiter
from relay.bootstrap import build_engine, in_process_api
from relay.connectors.http import load_connectors
from relay.core.engine.engine import Engine
from relay.db import models as m
from relay.seeding.generate import read
from relay.seeding.load import OFFER_APPROVER_EMAIL, load
from tests.simulation.harness import FakeClock, clean

pytestmark = pytest.mark.db

HR, EMPLOYEE = "hr.ops@relay.test", "neha.singh@relay.test"


@dataclass
class World:
    engine: Engine
    sessions: sessionmaker[Session]
    api: TestClient

    def login(self, email: str) -> TestClient:
        login_limiter.reset()
        token = self.api.post("/api/v1/auth/demo-login", json={"email": email}).json()["token"]
        return TestClient(self.api.app, headers={"Authorization": f"Bearer {token}"})

    def hire(self, **changes: Any) -> httpx.Response:
        hr = self.login(HR)
        manager = hr.get("/api/v1/hires/managers").json()[0]
        body = {
            "full_name": "Ira Menon",
            "personal_email": "ira.menon@relay.test",
            "role_title": "Analyst",
            "grade": "G2",
            "manager_code": manager["employee_code"],
            "joining_date": "2026-12-01",
            "annual_ctc_inr": 987654,
        }
        return hr.post("/api/v1/hires", json=body | changes)

    def decide(self, ref: str, option: str, reason: str = "") -> httpx.Response:
        with self.sessions() as s:
            tasks = s.scalars(select(m.HumanTask).where(m.HumanTask.run_id.is_(None)))
            task = next(t for t in tasks if (t.context_packet or {}).get("candidate_ref") == ref)
        return self.login(OFFER_APPROVER_EMAIL).post(
            f"/api/v1/tasks/{task.id}/decide", json={"option": option, "reason": reason}
        )

    def start(self, ref: str, email: str = HR) -> httpx.Response:
        return self.login(email).post(f"/api/v1/hires/{ref}/onboarding")

    def find(self, ref: str, email: str = HR) -> dict[str, Any]:
        rows = self.login(email).get("/api/v1/hires").json()
        found: dict[str, Any] = next(r for r in rows if r["candidate_ref"] == ref)
        return found


@pytest.fixture(scope="module")
def world(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    sa = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        load(s, read())
    transport = httpx.ASGITransport(app=create_app(MockSettings(slow_seconds=0, timeout_seconds=0)))
    engine = build_engine(
        sessions, connectors=load_connectors(transport=transport), clock=FakeClock()
    )
    api = in_process_api(engine, sessions, Path(tmp_path_factory.mktemp("uploads")))
    yield World(engine, sessions, api)
    sa.dispose()


def test_an_approved_hire_starts_onboarding_once(world: World) -> None:
    created = world.hire()
    assert created.status_code == 201, created.text
    ref = created.json()["candidate_ref"]
    assert created.json()["offer_status"] == "awaiting_approval"

    refused = world.start(ref)
    assert refused.status_code == 409
    assert "not been approved" in refused.json()["detail"]

    assert world.decide(ref, "approve").status_code == 200
    started = world.start(ref)
    assert started.status_code == 201, started.text
    assert world.start(ref).status_code == 409

    world.engine.run_until_idle()
    row = world.find(ref)
    assert row["run_id"] == started.json()["run_id"]
    with world.sessions() as s:
        run = s.get(m.WorkflowRun, started.json()["run_id"])
        assert run is not None and run.status is m.RunStatus.WAITING  # for the joiner's documents
        assert run.context["ctx"]["employee"]["manager_name"]


def test_a_rejected_offer_cannot_start(world: World) -> None:
    ref = world.hire(full_name="Dev Rao").json()["candidate_ref"]
    assert world.decide(ref, "reject", "Over budget").status_code == 200
    assert world.find(ref)["offer_status"] == "rejected"
    assert world.start(ref).status_code == 409


def test_hr_cannot_approve_the_offer_it_drafted(world: World) -> None:
    ref = world.hire(full_name="Tara Joshi").json()["candidate_ref"]
    with world.sessions() as s:
        tasks = s.scalars(select(m.HumanTask).where(m.HumanTask.run_id.is_(None)))
        task = next(t for t in tasks if (t.context_packet or {}).get("candidate_ref") == ref)
    for email in (HR, "hr.admin@relay.test"):
        response = world.login(email).post(
            f"/api/v1/tasks/{task.id}/decide", json={"option": "approve", "reason": ""}
        )
        assert response.status_code == 403


def test_pay_is_shown_only_to_the_approver_and_never_stored_in_plain_text(world: World) -> None:
    ref = world.hire(full_name="Om Shah").json()["candidate_ref"]
    assert world.find(ref)["annual_ctc_inr"] is None
    assert world.find(ref, OFFER_APPROVER_EMAIL)["annual_ctc_inr"] == 987654
    with world.sessions() as s:
        packets = [str(t.context_packet) for t in s.scalars(select(m.HumanTask))]
        events = [str(e.data) for e in s.scalars(select(m.AuditEvent))]
    assert not any("987654" in text for text in packets + events)


def test_a_seeded_candidate_without_approval_cannot_start(world: World) -> None:
    refs = {c["scenario"]: c["candidate_ref"] for c in read().candidates}
    assert world.start(refs["unapproved_offer"]).status_code == 409
    assert world.start(refs["clean"]).status_code == 201


@pytest.mark.parametrize(
    "changes",
    [
        {"joining_date": "2026-01-01"},
        {"manager_code": "TBO9999"},
        {"annual_ctc_inr": 0},
        {"personal_email": "not-an-email"},
    ],
)
def test_bad_details_are_refused(world: World, changes: dict[str, Any]) -> None:
    assert world.hire(**changes).status_code == 422


def test_employees_can_neither_see_nor_start_hires(world: World) -> None:
    client = world.login(EMPLOYEE)
    assert client.get("/api/v1/hires").status_code == 403
    assert client.get("/api/v1/hires/managers").status_code == 403
    assert client.post("/api/v1/hires/HIRE-0/onboarding").status_code == 403


def test_an_unknown_hire_is_not_found(world: World) -> None:
    assert world.start("HIRE-NOPE").status_code == 404
