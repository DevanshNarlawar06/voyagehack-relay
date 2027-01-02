"""The Owner's team, one-time sign-in links, and a new joiner's own page."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.access.service import become_employee
from relay.db import models as m
from tests.simulation.test_data_import import OWNER, world
from tests.simulation.test_talent import ADMIN, BOSS, HR, World

__all__ = ["world"]  # the same seeded world
pytestmark = pytest.mark.db
TEAM = "/api/v1/team"


def _invite(world: World, email: str = "new.hr@team.test", role: str = "hr_ops"):  # type: ignore[no-untyped-def]
    return world.login(OWNER).post(TEAM, json={"name": "New Hr", "email": email, "role": role})


def _join(world: World, token: str):  # type: ignore[no-untyped-def]
    return TestClient(world.api.app).post("/api/v1/auth/join", json={"token": token})


def _as(world: World, token: str) -> TestClient:
    session = _join(world, token)
    assert session.status_code == 200, session.text
    return TestClient(world.api.app, headers={"Authorization": f"Bearer {session.json()['token']}"})


def test_only_the_owner_decides_who_has_access(world: World) -> None:
    for email in (ADMIN, HR, BOSS):
        client = world.login(email)
        assert client.get(TEAM).status_code == 403
        body = {"name": "X", "email": "x@team.test", "role": "hr_admin"}
        assert client.post(TEAM, json=body).status_code == 403
        assert client.post(f"{TEAM}/removals", json={"email": ADMIN}).status_code == 403


def test_a_developer_adds_people_but_cannot_gain_or_remove_access(world: World) -> None:
    dev = world.login("developer@relay.test")
    team = dev.get(TEAM).json()
    assert not team["can_manage"] and "owner" not in team["roles"]
    body = {"name": "Added By Dev", "email": "by.dev@team.test", "role": "hr_ops"}
    assert dev.post(TEAM, json=body).status_code == 201
    for role in ("owner", "hr_admin"):
        raised = body | {"email": f"{role}2@team.test", "role": role}
        assert dev.post(TEAM, json=raised).status_code == 403
    who = {"email": "by.dev@team.test"}
    assert dev.post(f"{TEAM}/links", json=who).status_code == 403
    assert dev.post(f"{TEAM}/removals", json=who).status_code == 403
    assert (
        dev.post("/api/v1/imports/check", files={"files": ("a.csv", b"Emp ID")}).status_code == 403
    )
    assert world.login(OWNER).post(f"{TEAM}/removals", json=who).status_code == 204
    assert dev.post(TEAM, json=body).status_code == 409  # only the Owner gives it back


def test_the_owner_sees_no_hr_cases(world: World) -> None:
    owner = world.login(OWNER)
    for page in ("hires", "employees", "runs", "applications", "policies"):
        assert owner.get(f"/api/v1/{page}").status_code == 403, page


def test_an_invitation_works_once_and_ends_when_access_is_taken_away(world: World) -> None:
    made = _invite(world)
    assert made.status_code == 201, made.text
    token = made.json()["token"]
    # An invitation is not a session.
    raw = TestClient(world.api.app, headers={"Authorization": f"Bearer {token}"})
    assert raw.get("/api/v1/auth/me").status_code == 401
    client = _as(world, token)
    assert client.get("/api/v1/auth/me").json()["roles"] == ["hr_ops"]
    assert _join(world, token).status_code == 403
    assert _invite(world, role="hr_admin").status_code == 409  # never changes a sign-in

    removed = world.login(OWNER).post(f"{TEAM}/removals", json={"email": "new.hr@team.test"})
    assert removed.status_code == 204
    assert client.get("/api/v1/hires").status_code == 403
    emails = [u["email"] for u in world.login(OWNER).get("/api/v1/auth/demo-users").json()]
    assert "new.hr@team.test" not in emails


def test_inviting_the_same_person_at_once_makes_one_sign_in(world: World) -> None:
    owner = world.login(OWNER)
    body = {"name": "Race", "email": "race@team.test", "role": "hr_ops"}
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(lambda _: owner.post(TEAM, json=body).status_code, range(6)))
    assert codes == [201] + [409] * 5


def test_bad_links_and_roles_are_refused(world: World) -> None:
    for role in ("system", "manager", "new_joiner", "nonsense"):
        assert _invite(world, f"{role}@team.test", role).status_code == 409
    token = _invite(world, "late@team.test").json()["token"]
    assert _join(world, token[:-3] + "abc").status_code == 403
    world.clock.now += timedelta(days=3, minutes=1)
    assert _join(world, token).status_code == 403
    me = {"email": OWNER}
    assert world.login(OWNER).post(f"{TEAM}/removals", json=me).status_code == 409


def test_a_joiner_follows_their_own_onboarding(world: World, tmp_path: Path) -> None:
    hr = world.login(HR)
    boss = hr.get("/api/v1/hires/managers").json()[0]["employee_code"]
    joins = (world.clock().date() + timedelta(days=30)).isoformat()
    hire = hr.post(
        "/api/v1/hires",
        json={
            "full_name": "Juhi Nanda",
            "personal_email": "juhi@home.test",
            "role_title": "Analyst",
            "grade": "G2",
            "manager_code": boss,
            "joining_date": joins,
            "annual_ctc_inr": 900000,
        },
    ).json()
    link = f"/api/v1/hires/{hire['candidate_ref']}/sign-in-link"
    assert hr.post(link).status_code == 409  # not before the offer is approved
    with world.sessions() as s:
        task = s.scalars(
            select(m.HumanTask)
            .where(m.HumanTask.action == "hiring.offer.approve")
            .order_by(m.HumanTask.created_at.desc())
        ).first()
        assert task is not None
        task_id = task.id
    approver = world.login("offer.approver@relay.test")
    decided = approver.post(
        f"/api/v1/tasks/{task_id}/decide", json={"option": "approve", "reason": "Agreed"}
    )
    assert decided.status_code < 300, decided.text
    started = hr.post(f"/api/v1/hires/{hire['candidate_ref']}/onboarding")
    assert started.status_code == 201, started.text
    world.engine.run_until_idle()

    assert world.login(BOSS).post(link).status_code == 403
    made = hr.post(link)
    assert made.status_code == 200, made.text
    juhi = _as(world, made.json()["token"])
    mine = juhi.get("/api/v1/me/onboarding").json()
    assert mine["todo"] == "documents"
    assert [x["status"] for x in mine["stages"]] == ["now", "later", "later", "later", "later"]
    opened = juhi.post("/api/v1/me/onboarding/link").json()
    assert opened["todo"] == "documents" and opened["token"]
    for page in ("hires", "employees", "runs", "team"):
        assert juhi.get(f"/api/v1/{page}").status_code == 403, page
    # Once their documents are checked the same session is an employee's, and HR can still send a link.
    with world.sessions.begin() as s:
        person = s.scalar(select(m.Person.id).where(m.Person.email == "juhi@home.test"))
        assert person is not None
        assert become_employee(s, person)
        assert not become_employee(s, person)
    assert juhi.get("/api/v1/me/onboarding").json()["roles"] == ["employee"]
    for page in ("hires", "employees", "runs", "team"):
        assert juhi.get(f"/api/v1/{page}").status_code == 403, page
    assert hr.post(link).status_code == 200
    # A link never opens more than that: not for someone who was since given a wider role.
    with world.sessions.begin() as s:
        user = s.scalar(select(m.User).where(m.User.email == "juhi@home.test"))
        assert user is not None
        user.roles = ["hr_admin"]
    assert hr.post(link).status_code == 409
    with world.sessions.begin() as s:
        user = s.scalar(select(m.User).where(m.User.email == "juhi@home.test"))
        assert user is not None
        user.roles = ["employee"]
    # The invitation went to their own address, with a sign-in link and no role in the staff list.
    emails = [u["email"] for u in hr.get("/api/v1/auth/demo-users").json()]
    assert "juhi@home.test" not in emails
    # Nobody else has an onboarding to read.
    assert world.login(OWNER).get("/api/v1/me/onboarding").status_code == 403
