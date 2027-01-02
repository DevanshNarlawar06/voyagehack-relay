"""HR edits a workflow through the API: the edit runs, survives a restart and can be undone."""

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
from relay.core.audit.verifier import verify_chain
from relay.core.engine.engine import Engine
from relay.db import models as m
from tests.simulation.harness import FakeClock, clean

pytestmark = pytest.mark.db

HR, ADMIN, MANAGER = "ed.hr@relay.test", "ed.admin@relay.test", "ed.manager@relay.test"
NAME = "onboarding_probation"
PATH = f"/api/v1/workflows/{NAME}"
CHECK = {
    "id": "hr_papers",
    "block": "check",
    "after": "wait_for_probation_end",
    "who": "hr_ops",
    "text": "Is the review form filled in?",
}


@dataclass
class World:
    engine: Engine
    sessions: sessionmaker[Session]
    api: TestClient
    clock: FakeClock

    def login(self, email: str) -> TestClient:
        login_limiter.reset()
        token = self.api.post("/api/v1/auth/demo-login", json={"email": email}).json()["token"]
        return TestClient(self.api.app, headers={"Authorization": f"Bearer {token}"})

    def restart(self) -> Engine:
        return build_engine(self.sessions, connectors=self.engine.deps.connectors, clock=self.clock)

    def live(self, name: str = NAME) -> int:
        with self.sessions() as s:
            return s.scalars(
                select(m.WorkflowDefinition.version).where(
                    m.WorkflowDefinition.name == name,
                    m.WorkflowDefinition.status == m.DefinitionStatus.ACTIVE,
                )
            ).one()

    def start(self) -> Any:
        with self.sessions() as s:
            manager = s.scalars(select(m.User.id).where(m.User.email == MANAGER)).one()
        payload = {
            "employee_id": "E-1",
            "probation_end": "2026-11-10",
            "manager_user_id": str(manager),
        }
        return self.engine.handle_event(
            "employee.activated", payload, actor="system:test", subject_id="E-1"
        )[0]


@pytest.fixture
def world(db_url: str, tmp_path: Path) -> Iterator[World]:
    sa = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        s.query(m.WorkflowDraft).delete()
        for email, roles in ((HR, ["hr_ops"]), (ADMIN, ["hr_admin"]), (MANAGER, ["manager"])):
            s.add(m.User(email=email, display_name=email, roles=roles))
    transport = httpx.ASGITransport(app=create_app(MockSettings(slow_seconds=0, timeout_seconds=0)))
    clock = FakeClock()
    engine = build_engine(sessions, connectors=load_connectors(transport=transport), clock=clock)
    yield World(engine, sessions, in_process_api(engine, sessions, tmp_path), clock)
    sa.dispose()


def test_a_restart_changes_nothing_when_nobody_edited(world: World) -> None:
    def rows() -> list[tuple[str, int, str]]:
        with world.sessions() as s:
            found = s.scalars(select(m.WorkflowDefinition)).all()
            return sorted((r.name, r.version, r.status.value) for r in found)

    before = rows()
    world.restart()
    assert rows() == before
    assert ("onboarding", 3, "active") in before and ("onboarding", 2, "retired") in before


def test_an_edit_goes_live_runs_survives_a_restart_and_can_be_undone(world: World) -> None:
    hr, admin = world.login(HR), world.login(ADMIN)
    old_run = world.start()

    saved = hr.put(f"{PATH}/draft", json={"added": [CHECK]})
    assert saved.json()["ready"] is True, saved.text
    assert "HR checks: Is the review form filled in?" in saved.json()["summary"][0]
    assert world.live() == 1  # a draft changes nothing

    assert hr.post(f"{PATH}/activate").status_code == 403  # HR drafts, the HR admin makes it live
    live = admin.post(f"{PATH}/activate")
    assert live.json()["label"] == "Your version 1", live.text
    assert world.live() == 1001

    world.restart()
    assert world.live() == 1001, "a restart must not overwrite HR's version"
    assert world.live("onboarding") == 3

    new_run = world.start()
    world.clock.advance(days=3)
    world.engine.run_until_idle()
    with world.sessions() as s:
        open_tasks = {
            t.run_id: t for t in s.scalars(select(m.HumanTask).where(m.HumanTask.status == "open"))
        }
        assert open_tasks[old_run].action == "employment.probation.confirm"  # its own version
        check = open_tasks[new_run]
        assert (check.action, check.assignee_role) == ("hr.check", "hr_ops")
    shown = next(t for t in hr.get("/api/v1/tasks").json() if t["id"] == str(check.id))
    assert shown["context_packet"]["facts"] == {"What to check": CHECK["text"]}
    assert shown["title"] == "A check in the workflow"
    done = hr.post(f"/api/v1/tasks/{check.id}/decide", json={"option": "done", "reason": ""})
    assert done.status_code == 200, done.text
    world.engine.run_until_idle()
    with world.sessions() as s:
        actions = s.scalars(select(m.HumanTask.action).where(m.HumanTask.run_id == new_run)).all()
    assert "employment.probation.confirm" in actions

    back = admin.post(f"{PATH}/rollback", json={"version": 1})
    assert back.json()["label"] == "Built-in 1"
    world.restart()
    assert world.live() == 1
    with world.sessions() as s:
        audited = s.scalars(
            select(m.AuditEvent.action)
            .where(m.AuditEvent.subject_type == "workflow")
            .order_by(m.AuditEvent.seq)
        ).all()
        assert audited == ["workflow.activated", "workflow.rolled_back"]
        assert verify_chain(s).ok


def test_a_decision_cannot_be_removed_through_the_api(world: World) -> None:
    hr, admin = world.login(HR), world.login(ADMIN)
    saved = hr.put(f"{PATH}/draft", json={"removed": ["probation_confirmation"]})
    assert saved.json()["ready"] is False
    assert "A person has to decide here." in saved.json()["problems"][0]
    refused = admin.post(f"{PATH}/activate")
    assert refused.status_code == 422 and world.live() == 1
    assert hr.delete(f"{PATH}/draft").status_code == 204
    assert hr.get(PATH).json()["draft"] is None


def test_a_draft_from_an_older_version_cannot_overwrite_a_newer_one(world: World) -> None:
    admin = world.login(ADMIN)
    admin.put(f"{PATH}/draft", json={"added": [CHECK]})
    admin.post(f"{PATH}/activate")
    admin.put(f"{PATH}/draft", json={"removed": ["hr_papers"]})
    admin.post(f"{PATH}/rollback", json={"version": 1})
    assert admin.post(f"{PATH}/activate").status_code == 422
    assert "start again" in admin.post(f"{PATH}/check").json()["problems"][0]


def test_the_page_says_who_has_each_step_and_what_they_see(world: World) -> None:
    hr = world.login(HR)
    names = {w["name"]: w for w in hr.get("/api/v1/workflows").json()}
    assert names["onboarding"]["editable"] and not names["retention_sweeper"]["editable"]
    steps = {s["id"]: s for s in hr.get("/api/v1/workflows/onboarding").json()["step_list"]}
    read = steps["extract_documents"]
    assert (read["agent"], read["sees"]) == ("folio", ["Uploaded documents"])
    assert "Joiner and offer details" in read["not_shown"]
    assert steps["await_documents"]["remind_after_hours"] == [24, 48]
    assert [a["name"] for a in hr.get("/api/v1/agents").json()] == [
        "Folio", "Gauge", "Quill", "Dispatch", "Tempo",
    ]  # fmt: skip


def test_other_roles_cannot_read_or_edit_workflows(world: World) -> None:
    manager = world.login(MANAGER)
    assert manager.get("/api/v1/workflows").status_code == 403
    assert manager.put(f"{PATH}/draft", json={}).status_code == 403
    assert world.login(HR).get("/api/v1/workflows/nope").status_code == 404
    locked = world.login(ADMIN).put("/api/v1/workflows/data_request/draft", json={})
    assert locked.status_code == 409 and "law" in locked.json()["detail"]


def test_a_step_is_taken_out_put_back_and_taken_out_for_good(world: World) -> None:
    hr, admin = world.login(HR), world.login(ADMIN)
    path = "/api/v1/workflows/onboarding"
    steps = {s["id"]: s for s in hr.get(path).json()["step_list"]}
    assert steps["issue_access_card"]["can_remove"] and not steps["cross_check"]["can_remove"]
    assert steps["draft_manager_brief"]["used_by"] == ["notify_manager"]

    blocked = hr.put(f"{path}/draft", json={"removed": ["draft_manager_brief"]}).json()
    assert blocked["ready"] is False and "“Send the welcome note”" in blocked["problems"][0]
    assert admin.post(f"{path}/activate").status_code == 422

    taken_out = {"removed": ["issue_access_card"]}
    assert hr.put(f"{path}/draft", json=taken_out).json()["ready"] is True
    hr.put(f"{path}/draft", json={"removed": []})  # put back before anything went live
    assert hr.get(path).json()["draft"]["summary"] == []
    saved = hr.put(f"{path}/draft", json=taken_out).json()
    assert saved["summary"] == ["Taken out: Issue the access card"]
    assert world.live("onboarding") == 3
    assert hr.post(f"{path}/activate").status_code == 403

    assert admin.post(f"{path}/activate").status_code == 200
    after = {s["id"]: s for s in hr.get(path).json()["step_list"]}
    assert "issue_access_card" not in after
    assert "issue_access_card" not in after["schedule_day_one"]["needs"]
    with world.sessions() as s:
        event = s.scalars(
            select(m.AuditEvent).where(
                m.AuditEvent.action == "workflow.activated",
                m.AuditEvent.subject_type == "workflow",
                m.AuditEvent.subject_id == "onboarding",
            )
        ).one()
        assert event.data["changes"] == ["Taken out: Issue the access card"]
        assert event.data["drafted_by"] == HR
        assert verify_chain(s).ok


def test_a_running_case_keeps_a_step_taken_out_after_it_started(world: World) -> None:
    hr, admin = world.login(HR), world.login(ADMIN)
    hr.put(f"{PATH}/draft", json={"added": [CHECK]})
    admin.post(f"{PATH}/activate")
    old_run = world.start()
    hr.put(f"{PATH}/draft", json={"removed": ["hr_papers"]})
    assert admin.post(f"{PATH}/activate").status_code == 200
    new_run = world.start()
    world.clock.advance(days=3)
    world.engine.run_until_idle()
    with world.sessions() as s:
        tasks = s.scalars(select(m.HumanTask).where(m.HumanTask.status == "open")).all()
        actions = {t.run_id: t.action for t in tasks}
    assert actions == {old_run: "hr.check", new_run: "employment.probation.confirm"}
