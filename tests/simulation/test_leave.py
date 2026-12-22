"""Leave through the API: who may record it, what is refused, and what is kept."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from mocks.app import MockSettings, create_app
from relay.bootstrap import build_engine, in_process_api
from relay.connectors.http import load_connectors
from relay.core.engine.sealed import unseal
from relay.db import models as m
from relay.rules.dpdp import DpdpRules
from relay.seeding.generate import read
from relay.seeding.load import load
from tests.simulation.harness import FakeClock, clean
from tests.simulation.test_hiring import HR, World

pytestmark = pytest.mark.db

PERSON = "TBO1019"  # opening balance in the sample data: 10 earned, 5 casual, 2 sick on 9 Nov
NOW = datetime(2026, 11, 11, 6, 0, tzinfo=UTC)  # a Wednesday


@pytest.fixture(scope="module")
def shared(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    sa = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        load(s, read())
    transport = httpx.ASGITransport(app=create_app(MockSettings(slow_seconds=0, timeout_seconds=0)))
    clock = FakeClock()
    clock.now = NOW
    engine = build_engine(sessions, connectors=load_connectors(transport=transport), clock=clock)
    api = in_process_api(engine, sessions, Path(tmp_path_factory.mktemp("uploads")))
    yield World(engine, sessions, api)
    with sessions.begin() as s:
        s.execute(delete(m.LeaveEntry))
    sa.dispose()


@pytest.fixture()
def world(shared: World) -> Iterator[World]:
    """Every test starts from the sample balances and an active employee."""
    with shared.sessions.begin() as s:
        s.execute(delete(m.LeaveEntry))
        load(s, read())
        person = _employee(s)
        before = person.state, person.probation_end, person.last_working_day
        person.state = m.EmployeeState.ACTIVE
        person.probation_end = person.last_working_day = None
    yield shared
    with shared.sessions.begin() as s:
        person = _employee(s)
        person.state, person.probation_end, person.last_working_day = before


def _employee(s: Any) -> m.Employee:
    found = s.scalar(select(m.Employee).where(m.Employee.employee_code == PERSON))
    assert isinstance(found, m.Employee)
    return found


def path(world: World, suffix: str = "") -> str:
    with world.sessions() as s:
        return f"/api/v1/employees/{_employee(s).id}/leave{suffix}"


def take(
    world: World, kind: str, start: str, end: str | None = None, **more: Any
) -> httpx.Response:
    body = {"leave_type": kind, "start_date": start, "end_date": end or start, **more}
    return world.login(HR).post(path(world), json=body)


def left(body: dict[str, Any]) -> dict[str, tuple[float, float]]:
    return {b["leave_type"]: (b["left"], b["booked"]) for b in body["balances"]}


def test_hr_sees_the_sample_opening_balance(world: World) -> None:
    body = world.login(HR).get(path(world)).json()
    assert body["known"] and "placeholder" in body["source"]
    assert left(body) == {"earned": (10, 0), "casual": (5, 0), "sick": (2, 0)}


def test_leave_taken_and_booked_changes_the_balance_and_is_audited(world: World) -> None:
    assert take(world, "sick", "2026-11-10").status_code == 201
    booked = take(world, "earned", "2026-11-13", "2026-11-17")  # Fri to Tue: 3 working days
    assert booked.status_code == 201, booked.text
    half = take(world, "casual", "2026-11-11", half_day=True).json()
    assert left(half) == {"earned": (10, 3), "casual": (4.5, 0), "sick": (1, 0)}
    with world.sessions() as s:
        events = list(
            s.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "hr.leave.record"))
        )
    assert events and events[-1].actor_id == f"human:{HR}"


def test_leave_can_be_cancelled_once_and_the_record_stays(world: World) -> None:
    entry = next(
        e for e in take(world, "casual", "2026-11-10").json()["entries"] if e["entry"] == "taken"
    )
    hr = world.login(HR)
    done = hr.post(path(world, f"/{entry['id']}/cancel"))
    assert left(done.json())["casual"] == (5, 0)
    assert next(e for e in done.json()["entries"] if e["id"] == entry["id"])["cancelled"]
    assert hr.post(path(world, f"/{entry['id']}/cancel")).status_code == 409
    opening = next(e for e in done.json()["entries"] if e["entry"] == "opening")
    assert hr.post(path(world, f"/{opening['id']}/cancel")).status_code == 409


@pytest.mark.parametrize(
    ("kind", "start", "end", "status", "words"),
    [
        ("sick", "2026-11-10", "2026-11-12", 409, "Not enough sick leave: 2 days left"),
        ("earned", "2026-11-09", None, 409, "already includes"),
        ("casual", "2026-11-14", "2026-11-15", 422, "no working days"),
        ("casual", "2026-11-12", "2026-11-10", 422, "before the first day"),
        ("casual", "2026-12-31", "2027-01-01", 422, "year end"),
        ("casual", "2019-01-01", None, 422, "outside"),
    ],
)
def test_leave_that_cannot_be_right_is_refused(
    world: World, kind: str, start: str, end: str | None, status: int, words: str
) -> None:
    refused = take(world, kind, start, end)
    assert refused.status_code == status and words in refused.json()["detail"]


def test_the_same_day_cannot_be_recorded_twice(world: World) -> None:
    assert take(world, "casual", "2026-11-10").status_code == 201
    assert "already recorded" in take(world, "sick", "2026-11-10").json()["detail"]


def test_earned_leave_follows_the_probation_and_notice_rules(world: World) -> None:
    with world.sessions.begin() as s:
        _employee(s).probation_end = date(2026, 12, 1)
    assert "probation" in take(world, "earned", "2026-11-12").json()["detail"]
    assert take(world, "sick", "2026-11-12").status_code == 201
    with world.sessions.begin() as s:
        person = _employee(s)
        person.probation_end, person.state = None, m.EmployeeState.NOTICE
        person.last_working_day = date(2026, 12, 18)
    assert "manager's approval" in take(world, "earned", "2026-11-13").json()["detail"]
    assert take(world, "earned", "2026-11-13", manager_approved=True).status_code == 201
    assert take(world, "casual", "2026-12-21").status_code == 422  # after the last day


def test_an_unknown_balance_stays_unknown_until_hr_records_it(world: World) -> None:
    with world.sessions.begin() as s:
        s.execute(delete(m.LeaveEntry))
    hr = world.login(HR)
    empty = hr.get(path(world)).json()
    assert not empty["known"] and empty["balances"] == []
    assert "opening leave balance first" in take(world, "casual", "2026-11-10").json()["detail"]
    figures = {"as_of": "2026-11-10", "earned": 12.5, "casual": 3, "sick": 4}
    assert hr.post(path(world, "/opening"), json=figures | {"earned": 1.3}).status_code == 422
    assert (
        hr.post(path(world, "/opening"), json=figures | {"as_of": "2026-11-12"}).status_code == 422
    )
    saved = hr.post(path(world, "/opening"), json=figures)
    assert saved.status_code == 201 and left(saved.json())["earned"] == (12.5, 0)


def test_a_new_opening_balance_replaces_the_old_one_but_must_cover_later_leave(
    world: World,
) -> None:
    assert take(world, "sick", "2026-11-12", "2026-11-13").status_code == 201
    hr = world.login(HR)
    figures = {"as_of": "2026-11-10", "earned": 8, "casual": 3, "sick": 1}
    assert hr.post(path(world, "/opening"), json=figures).status_code == 409
    saved = hr.post(path(world, "/opening"), json=figures | {"sick": 2})
    assert left(saved.json()) == {"earned": (8, 0), "casual": (3, 0), "sick": (2, 2)}


def test_only_hr_can_see_or_record_leave_and_nobody_records_their_own(world: World) -> None:
    for email in ("finance.approver@relay.test", "auditor@relay.test"):
        assert world.login(email).get(path(world)).status_code == 403
    body = {"leave_type": "sick", "start_date": "2026-11-10", "end_date": "2026-11-10"}
    assert world.login("auditor@relay.test").post(path(world), json=body).status_code == 403
    with world.sessions.begin() as s:
        user = s.scalar(select(m.User).where(m.User.email == HR))
        assert user is not None
        user.person_id = _employee(s).person_id
    try:
        own = take(world, "sick", "2026-11-10")
        assert own.status_code == 403 and "Someone else in HR" in own.json()["detail"]
    finally:
        with world.sessions.begin() as s:
            user = s.scalar(select(m.User).where(m.User.email == HR))
            assert user is not None
            user.person_id = None


def test_a_leaver_who_has_gone_cannot_be_changed(world: World) -> None:
    with world.sessions.begin() as s:
        _employee(s).state = m.EmployeeState.EXITED
    assert "has left" in take(world, "sick", "2026-11-10").json()["detail"]


def test_a_person_gets_their_leave_records_in_a_data_export(world: World) -> None:
    with world.sessions.begin() as s:
        request = m.DataRequest(
            person_id=_employee(s).person_id, type=m.DataRequestType.ACCESS, status="open"
        )
        s.add(request)
        s.flush()
        request_id = str(request.id)
    export = DpdpRules(world.sessions).build_export(request_id)
    assert export["summary"]["leave_records"] == 3
    assert {row["type"] for row in unseal(export["package"])["leave"]} == {
        "earned",
        "casual",
        "sick",
    }
    with world.sessions.begin() as s:
        s.execute(delete(m.DataRequest).where(m.DataRequest.id == request_id))


def test_older_active_labour_rules_say_so_instead_of_failing(world: World) -> None:
    pack = yaml.safe_load(
        Path("definitions/policies/labour_rules.yaml").read_text(encoding="utf-8")
    )
    del pack["tables"]["leave"]["balances"]
    pack["version"] = 99
    with world.sessions.begin() as s:
        row = m.PolicyVersion(
            pack="labour_rules", version=99, content=yaml.safe_dump(pack), content_hash="x",
            tests_passed=True, activated_by="test", activated_at=NOW,
        )  # fmt: skip
        s.add(row)
    try:
        assert not world.login(HR).get(path(world)).json()["known"]
        assert "Activate version 3" in take(world, "sick", "2026-11-10").json()["detail"]
    finally:
        with world.sessions.begin() as s:
            s.execute(delete(m.PolicyVersion).where(m.PolicyVersion.version == 99))
