"""`relay up`: the no-Docker process runner, and the connection limit it needs on hosted Postgres."""

from __future__ import annotations

import socket
import time
from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from relay.config import Settings
from relay.db import session as db_session
from relay.local_stack import Service, Stack, StackError, child_env, plan, require_free_port

SLEEPER = Service("sleeper", ("-c", "import time; time.sleep(60)"))


@pytest.fixture()
def stacks() -> Iterator[list[Stack]]:
    started: list[Stack] = []
    yield started
    for stack in started:
        stack.stop()


def test_plan_starts_servers_before_workers_and_keeps_mocks_private() -> None:
    services = plan(host="0.0.0.0", api_port=8100, mocks_port=9100, workers=2)
    assert [s.name for s in services] == ["mocks", "api", "worker-1", "worker-2"]
    mocks, api = services[:2]
    assert mocks.args[mocks.args.index("--host") + 1] == "127.0.0.1"
    assert api.args[api.args.index("--host") + 1] == "0.0.0.0"
    assert api.health_url == "http://127.0.0.1:8100/api/v1/health"


def test_plan_adds_slack_only_when_asked() -> None:
    services = plan(host="127.0.0.1", api_port=1, mocks_port=2, workers=1, slack=True)
    assert services[-1].name == "slack"


def test_child_env_points_connectors_at_the_started_mocks() -> None:
    env = child_env({"KEEP": "1", "RELAY_MOCKS_URL": "http://elsewhere"}, 9100)
    assert env["KEEP"] == "1"
    assert env["RELAY_MOCKS_URL"] == env["RELAY_NOTIFY_URL"] == "http://127.0.0.1:9100"


def test_a_port_in_use_is_refused() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        with pytest.raises(StackError, match=str(port)):
            require_free_port(port)
    require_free_port(port)


def test_a_killed_service_is_restarted_and_stop_ends_it(stacks: list[Stack]) -> None:
    lines: list[str] = []
    stack = Stack([SLEEPER], _env(), echo=lines.append, min_uptime=0)
    stacks.append(stack)
    stack.start()
    process = stack._running["sleeper"][0]
    process.kill()
    process.wait()
    stack.check()
    replacement = stack._running["sleeper"][0]
    assert replacement.pid == stack.pids()["sleeper"] != process.pid
    assert replacement.poll() is None
    stack.stop()
    assert replacement.poll() is not None
    assert stack.pids() == {}


def test_a_service_that_dies_at_once_stops_the_stack(stacks: list[Stack]) -> None:
    stack = Stack([Service("broken", ("-c", "raise SystemExit(3)"))], _env(), echo=lambda _: None)
    stacks.append(stack)
    stack.start()
    stack._running["broken"][0].wait()
    with pytest.raises(StackError, match="exit code 3"):
        stack.check()


def test_a_server_that_exits_before_answering_is_reported(stacks: list[Stack]) -> None:
    broken = Service("api", ("-c", "raise SystemExit(4)"), "http://127.0.0.1:9/health")
    stack = Stack([broken], _env(), echo=lambda _: None)
    stacks.append(stack)
    started = time.monotonic()
    with pytest.raises(StackError, match="exit code 4"):
        stack.start(health_timeout=30)
    assert time.monotonic() - started < 25


def test_pool_limits_come_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(relay_db_pool_size=2, relay_db_max_overflow=1)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    engine = db_session.get_engine.__wrapped__("postgresql+psycopg://u:p@localhost:1/x")
    assert engine.pool.size() == 2
    assert engine.pool._max_overflow == 1
    engine.dispose()


def test_a_pool_without_connections_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(relay_db_pool_size=0)


def _env() -> dict[str, str]:
    import os

    return dict(os.environ)
