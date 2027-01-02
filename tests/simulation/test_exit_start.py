"""Starting an exit: once per person, and only when someone can accept it."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import aliased

from relay.db import models as m
from tests.simulation.test_data_import import world
from tests.simulation.test_talent import HR, World

__all__ = ["world"]
pytestmark = pytest.mark.db


def _resign(world: World, code: str) -> httpx.Response:
    client = world.login(HR)
    day = world.clock().date().isoformat()
    payload = {
        "employee_code": code,
        "resignation_date": day,
        "requested_last_day": day,
        "reason": "Moving city",
        "buyout_requested": False,
    }
    event = "employment.resignation.submitted"
    return client.post(
        "/api/v1/events", json={"event": event, "subject_id": code, "payload": payload}
    )


def _code(world: World, *, has_manager: bool) -> str:
    """A current employee whose manager can sign in, or one without a manager."""
    boss = aliased(m.Employee)
    query = select(m.Employee.employee_code).where(m.Employee.state == m.EmployeeState.ACTIVE)
    if has_manager:
        query = query.join(boss, boss.id == m.Employee.manager_id).join(
            m.User, m.User.person_id == boss.person_id
        )
    else:
        query = query.where(m.Employee.manager_id.is_(None))
    with world.sessions() as s:
        found = s.scalar(query.order_by(m.Employee.employee_code))
    assert found
    return found


def test_two_clicks_start_one_exit(world: World) -> None:
    code = _code(world, has_manager=True)
    with ThreadPoolExecutor(5) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: _resign(world, code), range(5)))
    assert codes == [202] + [409] * 4, _resign(world, code).text
    assert "already started" in _resign(world, code).json()["detail"]


def test_an_exit_nobody_can_accept_is_refused_with_the_reason(world: World) -> None:
    answer = _resign(world, _code(world, has_manager=False))
    assert answer.status_code == 409
    assert "no manager" in answer.json()["detail"]
    assert _resign(world, "TBO-NOBODY").status_code == 409


def test_an_event_without_its_details_is_refused(world: World) -> None:
    body = {"event": "data_request.created", "subject_id": "x", "payload": {}}
    assert world.login(HR).post("/api/v1/events", json=body).status_code == 422
