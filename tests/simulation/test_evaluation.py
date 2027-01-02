"""Every finished run is evaluated once, from what the real engine left in Postgres."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine as SAEngine
from sqlalchemy import create_engine, func, select

from relay.api.ratelimit import login_limiter
from relay.bootstrap import build_evaluator, in_process_api, run_worker
from relay.core.audit.verifier import verify_chain
from relay.core.engine.engine import Engine
from relay.db import models as m
from relay.evaluation import RunEvaluator
from tests.simulation.harness import World, build_world, clean

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def sa_engine(db_url: str) -> Iterator[SAEngine]:
    engine = create_engine(db_url, pool_size=10)
    yield engine
    clean(engine)
    engine.dispose()


@pytest.fixture()
def world(sa_engine: SAEngine) -> World:
    return build_world(sa_engine)


def _start(w: World, grade: str = "G4", subject: str = "c-1") -> uuid.UUID:
    return w.engine.start_run(
        "toy_onboarding",
        {"candidate": "c", "grade": grade},
        actor="test",
        subject_id=subject,
    )


def _finish(w: World, run_id: uuid.UUID) -> None:
    w.engine.run_until_idle()
    w.engine.record_subject_action(run_id, "documents.uploaded", {}, actor="subject")
    w.engine.run_until_idle()


def _result(w: World, run_id: uuid.UUID) -> m.RunEvaluation:
    with w.sessions() as s:
        return s.scalars(select(m.RunEvaluation).where(m.RunEvaluation.run_id == run_id)).one()


def _reasons(row: m.RunEvaluation) -> dict[str, list[str]]:
    return {c["check"]: c["reasons"] for c in row.checks if c["reasons"]}


def _login(w: World, *roles: str, person_id: uuid.UUID | None = None) -> TestClient:
    email = f"{uuid.uuid4().hex[:8]}@relay.test"
    with w.sessions.begin() as s:
        s.add(m.User(email=email, display_name="Reviewer", roles=list(roles), person_id=person_id))
    api = in_process_api(w.engine, w.sessions)
    login_limiter.reset()
    token = api.post("/api/v1/auth/demo-login", json={"email": email}).json()["token"]
    return TestClient(api.app, headers={"Authorization": f"Bearer {token}"})


def test_the_worker_evaluates_a_finished_run_once(world: World) -> None:
    run_id = _start(world)
    world.engine.run_until_idle()
    run_worker(world.engine, idle_sleep=0, max_passes=1)
    with world.sessions() as s:
        assert s.scalar(select(func.count()).select_from(m.RunEvaluation)) == 0  # still waiting
    _finish(world, run_id)
    run_worker(world.engine, idle_sleep=0, max_passes=3)
    row = _result(world, run_id)
    assert (row.verdict, _reasons(row)) == (m.EvaluationVerdict.PASS, {})
    assert (row.evaluator_version, row.settings_version) == (2, 1)
    with world.sessions() as s:
        events = s.scalars(
            select(m.AuditEvent).where(
                m.AuditEvent.run_id == run_id, m.AuditEvent.action == "run.evaluated"
            )
        ).all()
        assert [e.data["verdict"] for e in events] == ["pass"]
        assert verify_chain(s).ok


def test_two_workers_store_one_result(world: World) -> None:
    run_id = _start(world)
    _finish(world, run_id)
    first, second = build_evaluator(world.engine), build_evaluator(world.worker("w2"))
    pending = second._pending(10)
    assert first.evaluate_pending() == 1
    second._pending = lambda limit: pending  # type: ignore[method-assign]  # read before `first`
    assert second.evaluate_pending() == 0
    assert _result(world, run_id).verdict is m.EvaluationVerdict.PASS


def test_cancelled_and_failed_runs_need_review(world: World) -> None:
    cancelled = _start(world, subject="c-1")
    world.engine.run_until_idle()
    world.engine.cancel_run(cancelled, actor="human:hr", reason="Asha changed her mind")
    build_evaluator(world.engine).evaluate_all()
    row = _result(world, cancelled)
    assert _reasons(row) == {"outcome": ["The run was cancelled before it finished."]}
    assert "Asha" not in json.dumps(row.checks)


def test_a_reserved_decision_finished_by_someone_else_is_caught(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine refuses this now, but runs from before that could end this way."""
    monkeypatch.setattr(Engine, "_awaits_approver", lambda *_: False)
    run_id = _start(world, grade="G2")  # G2: probation is confirmed by the manager
    _finish(world, run_id)
    hr = world.user("hr_ops", "hr_admin")
    with world.sessions.begin() as s:
        step = s.scalars(
            select(m.StepRun).where(
                m.StepRun.run_id == run_id, m.StepRun.step_id == "probation_confirmation"
            )
        ).one()
        assert step.status is m.StepStatus.WAITING_HUMAN
        late = m.HumanTask(
            run_id=run_id,
            step_run_id=step.id,
            kind=m.HumanTaskKind.EXCEPTION,
            action="sla.escalation",
            assignee_role="hr_ops",
            options=["chase", "override", "fail"],
            status=m.HumanTaskStatus.OPEN,
        )
        s.add(late)
        s.flush()
        task_id = late.id
    world.engine.decide_task(
        task_id, user_id=hr, option="override", reason="overdue", output={"decision": "confirm"}
    )
    build_evaluator(world.engine).evaluate_all()
    assert _reasons(_result(world, run_id)) == {
        "rules": ["Probation confirmation is a reserved decision, but no approver decided it."]
    }


def test_a_message_with_unmasked_data_is_caught_without_repeating_it(world: World) -> None:
    with world.sessions.begin() as s:
        person = m.Person(full_name="Meera Iyer")
        s.add(person)
        s.flush()
        employee = m.Employee(person_id=person.id)
        s.add(employee)
        s.flush()
        subject = str(employee.id)
    run_id = _start(world, subject=subject)
    _finish(world, run_id)
    with world.sessions.begin() as s:
        for direction, text in (
            (m.PayloadDirection.OUT, "Welcome <PERSON_1>, write to <EMAIL_1>"),
            (m.PayloadDirection.OUT, "Welcome Meera Iyer, write to meera@example.com"),
            (m.PayloadDirection.IN, "Call 9876543210"),
        ):
            s.add(
                m.ModelPayload(run_id=run_id, direction=direction, masked_text=text, provider="x")
            )
    build_evaluator(world.engine).evaluate_all()
    row = _result(world, run_id)
    assert _reasons(row) == {
        "privacy": [
            "Email was not masked in 1 message to the AI model.",
            "The person's name was not masked in 1 message to the AI model.",
        ]
    }
    assert "eera" not in json.dumps(row.checks)


def test_a_kill_switch_holds_evaluation_until_it_is_released(world: World) -> None:
    run_id = _start(world)
    _finish(world, run_id)
    with world.sessions.begin() as s:
        switch = m.KillSwitch(scope=m.KillScope.WORKFLOW, target="toy_onboarding", set_by="test")
        s.add(switch)
    evaluator = build_evaluator(world.engine)
    world.engine.tick()  # reads the switches again
    assert evaluator.evaluate_pending() == 0
    with world.sessions.begin() as s:
        s.get_one(m.KillSwitch, switch.id).active = False
    world.engine.tick()
    assert evaluator.evaluate_pending() == 1
    assert _result(world, run_id).verdict is m.EvaluationVerdict.PASS


def test_one_broken_run_does_not_stop_the_others(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = [_start(world, subject=f"c-{n}") for n in range(2)]
    for run_id in runs:
        _finish(world, run_id)
    from relay.evaluation import service

    real = service.collect_facts

    def broken(session: Any, run: m.WorkflowRun, *more: Any) -> Any:
        if run.id == runs[0]:
            raise RuntimeError("unreadable")
        return real(session, run, *more)

    monkeypatch.setattr(service, "collect_facts", broken)
    evaluator: RunEvaluator = build_evaluator(world.engine)
    assert evaluator.evaluate_all() == 1
    assert _result(world, runs[1]).verdict is m.EvaluationVerdict.PASS


def test_results_and_reviews_through_the_api(world: World) -> None:
    passed, cancelled = _start(world, subject="c-1"), _start(world, subject="c-2")
    _finish(world, passed)
    hr = _login(world, "hr_ops")
    assert hr.get(f"/api/v1/runs/{passed}/evaluation").json() is None  # not evaluated yet
    world.engine.cancel_run(cancelled, actor="human:hr", reason="duplicate")
    build_evaluator(world.engine).evaluate_all()

    good = hr.get(f"/api/v1/runs/{passed}/evaluation").json()
    assert (good["verdict"], good["awaiting_review"], len(good["checks"])) == ("pass", False, 7)
    waiting = hr.get("/api/v1/evaluations/awaiting-review").json()
    assert [(w["run_id"], w["failed_checks"]) for w in waiting] == [(str(cancelled), ["outcome"])]
    totals = hr.get("/api/v1/evaluations/summary").json()
    assert (totals["evaluated"], totals["passed"], totals["needs_review"]) == (2, 1, 1)
    assert totals["by_workflow"]["toy_onboarding"]["failed_checks"] == {"outcome": 1}

    url = f"/api/v1/runs/{cancelled}/evaluation/review"
    assert _login(world, "auditor").post(url, json={"outcome": "no_problem"}).status_code == 403
    assert hr.post(url, json={"outcome": "fine"}).status_code == 422
    reviewed = hr.post(url, json={"outcome": "problem_found"}).json()
    assert (reviewed["review_outcome"], reviewed["reviewed_by"]) == ("problem_found", "Reviewer")
    assert reviewed["verdict"] == "needs_review"  # the fixed result stays
    assert hr.post(url, json={"outcome": "no_problem"}).status_code == 409
    assert hr.post(url.replace(str(cancelled), str(passed)), json={"outcome": "no_problem"}).status_code == 409  # fmt: skip
    assert hr.get("/api/v1/evaluations/awaiting-review").json() == []
    totals = hr.get("/api/v1/evaluations/summary").json()
    assert (totals["awaiting_review"], totals["problems_found"]) == (0, 1)


def test_nobody_reviews_the_run_about_themselves(world: World) -> None:
    with world.sessions.begin() as s:
        person = m.Person(full_name="Kabir Rao")
        s.add(person)
        s.flush()
        employee = m.Employee(person_id=person.id, employee_code=f"T-{uuid.uuid4().hex[:6]}")
        s.add(employee)
        s.flush()
        code, person_id = str(employee.employee_code), person.id
    run_id = _start(world, subject=code)
    world.engine.run_until_idle()
    world.engine.cancel_run(run_id, actor="human:hr", reason="x")
    build_evaluator(world.engine).evaluate_all()
    own = _login(world, "hr_ops", person_id=person_id)
    response = own.post(f"/api/v1/runs/{run_id}/evaluation/review", json={"outcome": "no_problem"})
    assert response.status_code == 403
