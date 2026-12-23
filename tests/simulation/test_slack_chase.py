"""Choosing "chase" on an overdue step sends a Slack message to whoever the step waits on."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Engine as SAEngine
from sqlalchemy import create_engine

from relay.api.deps import ApiServices
from relay.config import get_config
from relay.core.policy import PolicyService
from relay.db import models as m
from relay.slack.app import post_pending_notices
from relay.slack.service import SlackService
from tests.simulation.harness import TOY, World, build_world, clean
from tests.simulation.test_engine import _tasks

pytestmark = pytest.mark.db

HUMAN = "  - id: probation_confirmation\n    kind: human\n"
LATE = TOY.replace(HUMAN, HUMAN + "    sla: { escalate_after: 24h, escalate_to: hr_ops }\n")
ESCALATION = "sla.escalation"


class FakeSlack:
    """Records what would have been posted; `down` makes Slack fail."""

    def __init__(self, down: bool = False) -> None:
        self.down = down
        self.posts: list[tuple[str, str]] = []

    def chat_postMessage(self, *, channel: str, text: str) -> dict[str, Any]:
        """Keep the message."""
        if self.down:
            raise RuntimeError("slack is down")
        self.posts.append((channel, text))
        return {"ok": True, "ts": "1.0"}


@pytest.fixture(scope="module")
def sa_engine(db_url: str) -> Iterator[SAEngine]:
    engine = create_engine(db_url, pool_size=10)
    yield engine
    clean(engine)
    engine.dispose()


def _slack(w: World) -> SlackService:
    services = ApiServices(policy=PolicyService(), config=get_config(), engine=w.engine)
    return SlackService(w.sessions, services)


def _clear_reminders(w: World) -> None:
    """Post what is already waiting. The audit log is append-only, so other tests leave some."""
    while post_pending_notices(_slack(w), FakeSlack()):
        pass


def _user(w: World, name: str, role: str, slack_id: str | None = None) -> uuid.UUID:
    user_id = w.user(role)
    with w.sessions.begin() as s:
        user = s.get(m.User, user_id)
        assert user is not None
        user.display_name, user.slack_user_id = name, slack_id
    return user_id


def _overdue_decision(
    sa_engine: SAEngine, action: str = "employment.probation.confirm", role: str = "manager"
) -> tuple[World, m.HumanTask, m.HumanTask]:
    """A run whose human decision is a day late: that decision, and the escalation to HR."""
    text = LATE.replace("employment.probation.confirm", action)
    w = build_world(sa_engine, text.replace("assignee_role: manager", f"assignee_role: {role}"))
    run_id = w.engine.start_run(
        "toy_onboarding",
        {"candidate": "c", "grade": "G2", "subject_label": "Asha Rao"},
        actor="test",
        subject_id="c",
    )
    w.engine.run_until_idle()
    w.engine.record_subject_action(run_id, "documents.uploaded", actor="joiner")
    w.engine.run_until_idle()
    w.clock.advance(hours=25)
    w.engine.run_until_idle()
    _clear_reminders(w)
    tasks = {t.action: t for t in _tasks(w, run_id)}
    return w, tasks[action], tasks[ESCALATION]


def _overdue_upload(
    sa_engine: SAEngine, *, slack_id: str | None = None, subject_type: str = "employee"
) -> World:
    """A joiner who never uploaded, chased by HR."""
    w = build_world(sa_engine)
    run_id = w.engine.start_run(
        "toy_onboarding", {"candidate": "c", "grade": "G2"}, actor="test", subject_id="c"
    )
    with w.sessions.begin() as s:
        person = m.Person(full_name="Asha Rao")
        s.add(person)
        s.flush()
        employee = m.Employee(person_id=person.id, employee_code=f"T{uuid.uuid4().hex[:8]}")
        s.add(employee)
        s.add(
            m.User(
                email=f"{uuid.uuid4().hex[:8]}@relay.test",
                display_name="Asha Rao",
                roles=["employee"],
                person_id=person.id,
                slack_user_id=slack_id,
            )
        )
        s.flush()
        run = s.get(m.WorkflowRun, run_id)
        assert run is not None
        run.subject_id, run.subject_type = employee.employee_code, subject_type
    w.engine.run_until_idle()
    w.clock.advance(hours=73)
    w.engine.run_until_idle()
    _clear_reminders(w)
    (escalation,) = _tasks(w, run_id)
    w.engine.decide_task(escalation.id, user_id=_user(w, "Meera Nair", "hr_ops"), option="chase")
    return w


def _assign(w: World, task: m.HumanTask, user_id: uuid.UUID) -> None:
    with w.sessions.begin() as s:
        row = s.get(m.HumanTask, task.id)
        assert row is not None
        row.assignee_user_id = user_id


def test_the_named_approver_gets_one_direct_message(sa_engine: SAEngine) -> None:
    w, decision, escalation = _overdue_decision(sa_engine)
    _assign(w, decision, _user(w, "Vikram Shah", "manager", "UVIKRAM"))
    w.engine.decide_task(escalation.id, user_id=_user(w, "Meera Nair", "hr_ops"), option="chase")

    service, down, slack = _slack(w), FakeSlack(down=True), FakeSlack()
    assert post_pending_notices(service, down) == 0  # an outage only delays it
    assert post_pending_notices(service, slack) == 1
    [(channel, text)] = slack.posts
    assert channel == "UVIKRAM"
    assert text.startswith("Reminder for Vikram Shah: *probation confirmation*")
    assert "Meera Nair asked for an update" in text
    assert post_pending_notices(service, slack) == 0  # never twice


def test_a_role_with_a_channel_is_chased_there(sa_engine: SAEngine) -> None:
    w, _, escalation = _overdue_decision(sa_engine, "payroll.fnf.signoff", "approver_finance")
    w.engine.decide_task(escalation.id, user_id=w.user("hr_ops"), option="chase")
    slack = FakeSlack()
    post_pending_notices(_slack(w), slack)
    [(channel, text)] = slack.posts
    assert channel == "#approvals" and "Reminder for approver finance" in text


def test_hr_is_told_when_the_approver_is_not_on_slack(sa_engine: SAEngine) -> None:
    w, decision, escalation = _overdue_decision(sa_engine)
    _assign(w, decision, _user(w, "Vikram Shah", "manager"))
    w.engine.decide_task(escalation.id, user_id=w.user("hr_ops"), option="chase")
    slack = FakeSlack()
    post_pending_notices(_slack(w), slack)
    [(channel, text)] = slack.posts
    assert channel == "#hr-ops" and "can't reach Vikram Shah on Slack" in text


def test_nobody_is_chased_for_something_already_done(sa_engine: SAEngine) -> None:
    w, decision, escalation = _overdue_decision(sa_engine)
    w.engine.decide_task(escalation.id, user_id=w.user("hr_ops"), option="chase")
    w.engine.decide_task(decision.id, user_id=w.user("manager"), option="confirm")
    slack = FakeSlack()
    assert post_pending_notices(_slack(w), slack) == 0 and slack.posts == []


def test_a_joiner_on_slack_is_messaged_and_one_who_is_not_goes_to_hr(sa_engine: SAEngine) -> None:
    slack = FakeSlack()
    post_pending_notices(_slack(_overdue_upload(sa_engine, slack_id="UASHA")), slack)
    [(channel, text)] = slack.posts
    assert channel == "UASHA" and "*await documents*" in text

    slack = FakeSlack()
    post_pending_notices(_slack(_overdue_upload(sa_engine)), slack)
    [(channel, text)] = slack.posts
    assert channel == "#hr-ops" and "can't reach Asha Rao on Slack" in text


def test_an_applicant_is_never_chased(sa_engine: SAEngine) -> None:
    """In hiring, the step that waits for an offer waits for HR, not for the applicant."""
    slack = FakeSlack()
    w = _overdue_upload(sa_engine, slack_id="UASHA", subject_type="applicant")
    post_pending_notices(_slack(w), slack)
    [(channel, text)] = slack.posts
    assert channel == "#hr-ops" and "Asha" not in text
