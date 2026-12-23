"""Only the approver completes a reserved decision, however late it is or whatever went wrong."""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from sqlalchemy import Engine as SAEngine
from sqlalchemy import create_engine, update

from relay.core.engine.engine import TaskDecisionRefused
from relay.db import models as m
from tests.simulation.harness import TOY, World, build_world
from tests.simulation.test_engine import _run, _steps, _tasks

pytestmark = pytest.mark.db

LATE = TOY.replace(
    '    when: "ctx.probation_months > 3"\n',
    '    when: "ctx.probation_months > 3"\n    sla: { escalate_after: 72h, escalate_to: hr_ops }\n',
)
RESERVED_ORDER = TOY.replace("assets.laptop.allocate\n", "payroll.fnf.signoff\n")


@pytest.fixture(scope="module")
def sa_engine(db_url: str) -> Iterator[SAEngine]:
    engine = create_engine(db_url, pool_size=10)
    yield engine
    engine.dispose()


class Sent:
    """Records who was notified."""

    def __init__(self) -> None:
        self.chased: list[str] = []

    def notify(self, team: str, template: str, facts: Mapping[str, Any]) -> None:
        """Keep the receivers of a chase."""
        if template == "chase":
            self.chased.append(team)


def _start(w: World) -> uuid.UUID:
    return w.engine.start_run(
        "toy_onboarding", {"candidate": "c", "grade": "G2"}, actor="test", subject_id="c"
    )


def _to_provisioning(w: World) -> uuid.UUID:
    run_id = _start(w)
    w.engine.run_until_idle()
    w.engine.record_subject_action(run_id, "documents.uploaded", actor="joiner")
    w.engine.run_until_idle()
    return run_id


def _overdue(sa_engine: SAEngine) -> tuple[World, uuid.UUID, m.HumanTask, m.HumanTask]:
    """A run whose manager is late: the manager's own task, and the escalation to HR."""
    w = build_world(sa_engine, LATE)
    run_id = _to_provisioning(w)
    w.clock.advance(hours=73)
    w.engine.run_until_idle()
    tasks = {t.kind: t for t in _tasks(w, run_id)}
    return (
        w,
        run_id,
        tasks[m.HumanTaskKind.RESERVED_DECISION],
        tasks[m.HumanTaskKind.EXCEPTION],
    )


def test_an_overdue_reserved_decision_stays_with_its_approver(sa_engine: SAEngine) -> None:
    w, run_id, decision, escalation = _overdue(sa_engine)
    assert escalation.assignee_role == "hr_ops"
    assert escalation.options == ["chase", "fail"]
    with pytest.raises(TaskDecisionRefused):
        w.engine.decide_task(
            escalation.id, user_id=w.user("hr_ops"), option="override", reason="late"
        )
    w.engine.decide_task(decision.id, user_id=w.user("manager"), option="confirm")
    w.engine.run_until_idle()
    assert _run(w, run_id).status is m.RunStatus.COMPLETED


def test_an_escalation_opened_before_this_rule_cannot_be_used(sa_engine: SAEngine) -> None:
    w, run_id, decision, escalation = _overdue(sa_engine)
    with w.sessions.begin() as s:
        s.execute(
            update(m.HumanTask)
            .where(m.HumanTask.id == escalation.id)
            .values(options=["chase", "override", "fail"])
        )
    for roles in (("hr_ops",), ("hr_ops", "hr_admin"), ("hr_ops", "manager")):
        with pytest.raises(TaskDecisionRefused, match="reserved decision for manager"):
            w.engine.decide_task(
                escalation.id,
                user_id=w.user(*roles),
                option="override",
                reason="late",
                output={"decision": "confirm"},
            )
    assert _steps(w, run_id)["probation_confirmation"].status is m.StepStatus.WAITING_HUMAN
    assert {t.id for t in _tasks(w, run_id)} == {decision.id, escalation.id}  # both still open


def test_chasing_reaches_whoever_the_step_waits_on(sa_engine: SAEngine) -> None:
    w, _, _, escalation = _overdue(sa_engine)
    w.engine.deps.notifier = sent = Sent()
    w.engine.decide_task(escalation.id, user_id=w.user("hr_ops"), option="chase")
    assert sent.chased == ["manager"]

    w = build_world(sa_engine)
    run_id = _start(w)
    w.engine.run_until_idle()
    w.clock.advance(hours=73)
    w.engine.run_until_idle()
    (late_joiner,) = _tasks(w, run_id)
    assert late_joiner.options == ["chase", "override", "fail"]  # nothing reserved here
    w.engine.deps.notifier = sent = Sent()
    w.engine.decide_task(late_joiner.id, user_id=w.user("hr_ops"), option="chase")
    assert sent.chased == ["subject"]


def test_an_error_before_the_approval_cannot_be_overridden(sa_engine: SAEngine) -> None:
    broken = RESERVED_ORDER.replace("ctx.laptop.price_inr", "ctx.laptop.no_such_field")
    w = build_world(sa_engine, broken)
    run_id = _to_provisioning(w)
    (task,) = _tasks(w, run_id)
    assert task.kind is m.HumanTaskKind.EXCEPTION
    assert task.options == ["retry", "fail"]


def test_an_error_after_the_approval_can_be_overridden(sa_engine: SAEngine) -> None:
    w = build_world(sa_engine, RESERVED_ORDER)
    w.assets.faults = ["permanent"]
    run_id = _to_provisioning(w)
    (approval,) = _tasks(w, run_id)
    assert approval.kind is m.HumanTaskKind.RESERVED_DECISION
    w.engine.decide_task(approval.id, user_id=w.user("approver_finance"), option="approve")
    w.engine.run_until_idle()
    (failed,) = _tasks(w, run_id)
    assert failed.options == ["retry", "override", "fail"]
    w.engine.decide_task(
        failed.id, user_id=w.user("hr_ops"), option="override", reason="done by hand"
    )
    assert _steps(w, run_id)["order_laptop"].status is m.StepStatus.SUCCEEDED
