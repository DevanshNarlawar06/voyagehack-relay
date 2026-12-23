"""The API with its worker in one process (`create_app_with_worker`)."""

from __future__ import annotations

import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from relay import bootstrap
from relay.config import get_config
from relay.models.router import preload


class _Engine:
    """Counts ticks, and fails the first one."""

    def __init__(self) -> None:
        self.ticks = 0

    def tick(self) -> Any:
        self.ticks += 1
        if self.ticks == 1:
            raise RuntimeError("database went away")
        return SimpleNamespace(busy=False)


class _Evaluator:
    """No finished runs to evaluate."""

    def evaluate_pending(self) -> int:
        return 0


@pytest.fixture(autouse=True)
def _no_evaluator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bootstrap, "build_evaluator", lambda _: _Evaluator())


def _wait_for(condition: Any) -> bool:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


def _worker_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == "relay-worker"]


def test_the_worker_survives_an_error_and_stops_when_told() -> None:
    engine, stop = _Engine(), threading.Event()
    thread = threading.Thread(
        target=bootstrap._work_until, args=(engine, stop), kwargs={"pause": 0.01}
    )
    thread.start()
    assert _wait_for(lambda: engine.ticks >= 3)
    stop.set()
    thread.join(5)
    assert not thread.is_alive()


def test_the_worker_runs_only_while_the_api_does(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _Engine()
    monkeypatch.setattr(bootstrap, "create_app", FastAPI)
    monkeypatch.setattr(bootstrap, "build_engine", lambda **_: engine)
    app = bootstrap.create_app_with_worker()
    assert engine.ticks == 0
    with TestClient(app):
        assert _wait_for(lambda: engine.ticks >= 1)
        assert len(_worker_threads()) == 1
    assert _worker_threads() == []


def test_the_model_library_is_loaded_early_only_for_hosted_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "litellm", ModuleType("litellm"))
    models = get_config().models
    offline = models.model_copy(update={"tiers": {"tier1": "mock", "tier2": "mock"}})
    hosted = models.model_copy(update={"tiers": {"tier1": "mock", "tier2": "gemini_flash"}})
    assert preload(offline) is False
    assert preload(hosted) is True


def test_a_missing_model_library_does_not_stop_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_: object) -> bool:
        raise ImportError("litellm")

    monkeypatch.setattr(bootstrap, "preload", missing)
    engine, stop = _Engine(), threading.Event()
    thread = threading.Thread(
        target=bootstrap._work_until, args=(engine, stop), kwargs={"pause": 0.01}
    )
    thread.start()
    assert _wait_for(lambda: engine.ticks >= 1)
    stop.set()
    thread.join(5)
    assert not thread.is_alive()
