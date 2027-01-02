"""Discord and WhatsApp end to end on the real engine: link, card, reason, decision, reminders."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from relay.api.app import create_app
from relay.api.deps import get_session, issue_token
from relay.chat_apps import accounts
from relay.chat_apps.accounts import Sender
from relay.chat_apps.cards import Card
from relay.chat_apps.service import HOW_TO_LINK, ChatApps
from relay.chat_apps.whatsapp import WhatsAppBot, WindowClosed
from relay.core.audit.verifier import verify_chain
from relay.db import models as m
from relay.slack.app import reply_to_dm
from tests.simulation.test_slack import World, world  # noqa: F401
from tests.unit.test_chat_apps import webhook

pytestmark = pytest.mark.db
HR = "hr.ops@relay.test"
PHONE = Sender(key="IN.77", address="919800000001")


class FakeMeta:
    """Records messages, and can refuse like Meta does."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, Mapping[str, Any]]] = []
        self.refuse: Exception | None = None

    def send(self, address: str, message: Mapping[str, Any]) -> None:
        if self.refuse and message["type"] != "template":
            raise self.refuse
        self.sent.append((address, message))


@pytest.fixture(scope="module", autouse=True)
def _no_documents_left(world: World) -> Iterator[None]:  # noqa: F811
    """The joiner's run is never finished here, and later tests expect every document checked."""
    yield
    with world.sessions.begin() as s:
        joiner = select(m.UploadLink.person_id).where(m.UploadLink.run_id == world.run_id)
        s.execute(delete(m.Document).where(m.Document.person_id.in_(joiner)))


@pytest.fixture(autouse=True)
def _unlinked(world: World) -> Iterator[None]:  # noqa: F811
    with world.sessions() as s:
        before = list(s.scalars(select(m.HumanTask.id)))
    yield
    with world.sessions.begin() as s:
        s.execute(delete(m.ChatAccount))
        s.execute(delete(m.ChatLinkCode))
        s.execute(delete(m.HumanTask).where(m.HumanTask.id.not_in(before)))


def _service(w: World, app: Any = "whatsapp") -> ChatApps:
    return ChatApps(w.sessions, w.service.services, app, "https://relay.test")


def _user(w: World, email: str) -> m.User:
    with w.sessions() as s:
        user = s.scalar(select(m.User).where(m.User.email == email))
        assert user is not None
        return user


def _code(w: World, email: str = HR, app: Any = "whatsapp") -> str:
    with w.sessions.begin() as s:
        user = s.scalar(select(m.User).where(m.User.email == email))
        assert user is not None
        return accounts.issue_code(s, user, app, w.clock())[0]


def _linked(w: World, sender: Sender = PHONE, email: str = HR, app: Any = "whatsapp") -> ChatApps:
    service = _service(w, app)
    (hello,) = service.receive(sender, f"link {_code(w, email, app)}")
    assert "connected as" in str(hello)
    return service


def _task(w: World, action: str, role: str = "hr_ops", **over: Any) -> str:
    with w.sessions.begin() as s:
        packet = {"title": "Approve the offer for Diya Kapoor", "summary": "Pays 24 lakh"}
        task = m.HumanTask(
            **{
                "kind": m.HumanTaskKind.EXCEPTION,
                "action": action,
                "assignee_role": role,
                "options": ["acknowledged"],
                "context_packet": packet,
            }
            | over
        )
        s.add(task)
        s.flush()
        return str(task.id)


def _conflict_id(w: World) -> str:
    with w.sessions() as s:
        found = s.scalar(
            select(m.HumanTask.id).where(
                m.HumanTask.run_id == w.run_id, m.HumanTask.kind == m.HumanTaskKind.CONFLICT
            )
        )
        assert found is not None
        return str(found)


def _bot(w: World, template: str = "") -> tuple[WhatsAppBot, FakeMeta]:
    meta = FakeMeta()
    bot = WhatsAppBot(
        _service(w),
        meta,
        phone_number_id="111",
        app_secret="s3",
        verify_token="v",
        template=template,
    )
    return bot, meta


# ---------------------------------------------------------------- linking


def test_a_stranger_gets_instructions_then_silence(world: World) -> None:  # noqa: F811
    service = _service(world)
    answers = [service.receive(PHONE, "what is my notice period?") for _ in range(7)]
    assert answers[0] == [HOW_TO_LINK] and answers[-1] == []


def test_a_code_works_once_and_only_in_time(world: World) -> None:  # noqa: F811
    code = _code(world)
    service = _service(world)
    world.clock.advance(minutes=11)
    assert "expired" in str(service.receive(PHONE, code)[0])
    fresh = _code(world)
    assert "connected as" in str(service.receive(PHONE, fresh)[0])
    other = Sender(key="IN.88", address="919800000002")
    assert "expired" in str(service.receive(other, fresh)[0])
    with world.sessions() as s:
        account = s.scalar(select(m.ChatAccount))
        assert account is not None and account.address == PHONE.address
        raw = s.execute(select(func.row_to_json(m.ChatAccount.__table__.table_valued()))).scalar()
        assert PHONE.address not in str(raw) and PHONE.key not in str(raw)
        assert verify_chain(s).ok


def test_one_account_cannot_serve_two_people(world: World) -> None:  # noqa: F811
    _linked(world)
    with world.sessions.begin() as s:
        admin = s.scalar(select(m.User).where(m.User.email == "hr.admin@relay.test"))
        assert admin is not None
        code, _ = accounts.issue_code(s, admin, "whatsapp", world.clock())
        with pytest.raises(accounts.LinkRefused):
            accounts.link(s, "whatsapp", PHONE, code, world.clock())
        s.rollback()


def test_disconnecting_forgets_the_account(world: World) -> None:  # noqa: F811
    service = _linked(world)
    assert "Disconnected" in str(service.receive(PHONE, "Stop")[0])
    assert service.receive(PHONE, "inbox") == [HOW_TO_LINK]


def test_someone_who_has_left_is_disconnected(world: World) -> None:  # noqa: F811
    with world.sessions() as s:
        email = s.scalar(
            select(m.User.email)
            .join(m.Employee, m.Employee.person_id == m.User.person_id)
            .where(m.Employee.state == m.EmployeeState.ACTIVE)
            .limit(1)
        )
    assert email is not None
    service = _linked(world, email=email)
    person = _user(world, email).person_id

    def become(state: m.EmployeeState) -> None:
        with world.sessions.begin() as s:
            row = s.scalar(select(m.Employee).where(m.Employee.person_id == person))
            assert row is not None
            row.state = state

    def linked() -> int | None:
        with world.sessions() as s:
            return s.scalar(select(func.count()).select_from(m.ChatAccount))

    become(m.EmployeeState.EXITED)
    try:
        assert service.receive(PHONE, "inbox") == [HOW_TO_LINK]
        assert linked() == 0
        become(m.EmployeeState.ACTIVE)
        _linked(world, email=email)
        become(m.EmployeeState.EXITED)
        assert linked() == 1 and service.outbox() == []
        assert linked() == 0  # the number is forgotten even if they never write again
    finally:
        become(m.EmployeeState.ACTIVE)


def test_slack_accounts_link_with_the_same_code(world: World) -> None:  # noqa: F811
    email = "hr.admin@relay.test"
    code = _code(world, email, "slack")
    event = {"channel_type": "im", "user": "UADMIN", "text": f"link {code}"}
    try:
        assert "connected as" in str(reply_to_dm(world.service, event))
        assert _user(world, email).slack_user_id == "UADMIN"
    finally:
        with world.sessions.begin() as s:
            user = s.scalar(select(m.User).where(m.User.email == email))
            assert user is not None
            user.slack_user_id = None


# ---------------------------------------------------------------- what may be decided in chat


@pytest.mark.parametrize(
    ("action", "over"),
    [
        ("hiring.offer.approve", {"kind": m.HumanTaskKind.RESERVED_DECISION}),
        ("hiring.interview.record", {}),
        ("employment.resignation.accept", {}),
        ("employment.probation.confirm", {}),
        ("payroll.fnf.signoff", {}),
        ("payroll.employee.create", {"kind": m.HumanTaskKind.OUTAGE}),
        ("data_request.erasure.decide", {}),
        ("posh.case.route", {"kind": m.HumanTaskKind.ROUTE_ONLY}),
        ("something.new", {"kind": m.HumanTaskKind.RESERVED_DECISION}),
    ],
)
def test_sensitive_tasks_name_nobody_and_cannot_be_decided(
    world: World,  # noqa: F811
    action: str,
    over: dict[str, Any],
) -> None:
    service = _linked(world)
    task_id = _task(world, action, **over)
    (item,) = service.outbox()
    assert isinstance(item.content, Card) and item.content.options == ()
    assert "Diya" not in str(item.content) and "lakh" not in str(item.content)
    assert item.content.url == f"https://relay.test/inbox?task={task_id}"
    for outcome in (
        service.press(PHONE, task_id, "acknowledged"),
        service.decide(PHONE, task_id, "acknowledged", "because"),
    ):
        assert outcome.kind == "refused" and "website" in outcome.text
    with world.sessions() as s:
        task = s.get(m.HumanTask, uuid.UUID(task_id))
        assert task is not None and task.status is m.HumanTaskStatus.OPEN


def test_an_overdue_step_is_judged_by_what_the_step_does(world: World) -> None:  # noqa: F811
    service = _linked(world)
    with world.sessions() as s:
        steps = {
            row.step_id: row.id
            for row in s.scalars(select(m.StepRun).where(m.StepRun.run_id == world.run_id))
        }
    for step, sensitive in (("setup_payroll", True), ("order_laptop", False)):
        _task(
            world,
            "sla.escalation",
            run_id=world.run_id,
            step_run_id=steps[step],
            options=["chase", "fail"],
        )
        card = service.outbox()[-1].content
        assert isinstance(card, Card) and (card.options == ()) is sensitive
        with world.sessions.begin() as s:
            s.execute(delete(m.HumanTask).where(m.HumanTask.action == "sla.escalation"))


def test_only_the_right_person_can_decide(world: World) -> None:  # noqa: F811
    service = _linked(world)
    theirs = _task(world, "assets.laptop.allocate", role="approver_it_spend")
    assert service.outbox() == []
    assert "not yours" in service.press(PHONE, theirs, "acknowledged").text
    stranger = Sender(key="IN.99", address="919800000009")
    assert service.press(stranger, theirs, "acknowledged").kind == "refused"
    assert service.press(PHONE, "not-a-task", "acknowledged").kind == "refused"


# ---------------------------------------------------------------- messages


def test_questions_are_answered_and_resigning_needs_the_website(world: World) -> None:  # noqa: F811
    service = _linked(world)
    (answer,) = service.receive(PHONE, "How many leaves do I get in probation?")
    assert "Source:" in str(answer)
    with world.sessions() as s:
        before = s.scalar(select(func.count()).select_from(m.WorkflowRun))
    service.receive(PHONE, "I want to resign")
    with world.sessions() as s:
        assert s.scalar(select(func.count()).select_from(m.WorkflowRun)) == before
        channels = set(s.scalars(select(m.Conversation.channel)))
    assert "whatsapp" in channels


def test_a_confidential_message_reaches_hr_without_a_model(world: World) -> None:  # noqa: F811
    service = _linked(world)

    class NoModel:
        def run(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("a model read a confidential message")

    real = service.services.intake
    service.services.intake = NoModel()  # type: ignore[assignment]
    try:
        (answer,) = service.receive(PHONE, "Confidential: my manager shouts at me")
    finally:
        service.services.intake = real
    assert "in confidence" in str(answer)


def test_many_new_things_arrive_as_one_line(world: World) -> None:  # noqa: F811
    service = _linked(world)
    for _ in range(4):
        _task(world, "chat.question")
    sent: list[Any] = []
    assert service.deliver(lambda address, content: sent.append(content)) == 1
    assert "4 new things" in sent[0]
    assert service.deliver(lambda address, content: sent.append(content)) == 0
    head, *cards = service.receive(PHONE, "inbox")
    assert "waiting for you" in str(head) and cards


def test_one_unreachable_person_is_left_alone_for_a_while(world: World) -> None:  # noqa: F811
    service = _linked(world)
    _task(world, "chat.question")
    tries: list[str] = []

    def broken(address: str, _: Any) -> None:
        tries.append(address)
        raise RuntimeError

    assert service.deliver(broken) == service.deliver(broken) == 0
    assert len(tries) == 1
    world.clock.advance(minutes=11)
    assert service.deliver(lambda *_: None) == 1


# ---------------------------------------------------------------- WhatsApp's 24 hours


def test_outside_the_window_one_template_a_day_then_the_card(world: World) -> None:  # noqa: F811
    _linked(world)
    bot, meta = _bot(world, template="relay_waiting")
    _task(world, "chat.question")
    world.clock.advance(hours=25)
    assert bot.deliver() == 1 and bot.deliver() == 0
    assert [message["type"] for _, message in meta.sent] == ["template"]
    bot.handle(
        webhook({"id": "n1", "from_user_id": PHONE.key, "from": PHONE.address, "type": "button"})
    )
    meta.sent.clear()
    assert bot.deliver() == 1
    assert meta.sent[0][1]["type"] == "interactive"


def test_when_meta_says_the_window_closed_nothing_is_lost(world: World) -> None:  # noqa: F811
    _linked(world)
    bot, meta = _bot(world)
    _task(world, "chat.question")
    meta.refuse = WindowClosed()
    assert bot.deliver() == 0 and meta.sent == []
    meta.refuse = None
    bot.service.receive(PHONE, "help")
    assert bot.deliver() == 1


# ---------------------------------------------------------------- the API


@pytest.fixture
def api(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, FakeMeta]]:  # noqa: F811
    for name in ("ACCESS_TOKEN", "PHONE_NUMBER_ID", "APP_SECRET", "VERIFY_TOKEN"):
        monkeypatch.setenv(f"WHATSAPP_{name}", "x")
    monkeypatch.setenv("WHATSAPP_NUMBER", "15550001111")
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    app = create_app(world.service.services)
    app.state.whatsapp, meta = _bot(world)

    def session() -> Iterator[Any]:
        with world.sessions() as s:
            yield s

    app.dependency_overrides[get_session] = session
    with TestClient(app) as client:
        yield client, meta


def _post(client: TestClient, payload: Any, secret: str = "s3") -> int:
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    sent = client.post(
        "/api/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": signature}
    )
    return sent.status_code


def _press(message_id: str, task_id: str, option: str) -> dict[str, Any]:
    reply = {"type": "button_reply", "button_reply": {"id": f"{task_id}:{option}"}}
    return webhook(
        {"id": message_id, "from": PHONE.address, "from_user_id": PHONE.key, "type": "interactive",
         "interactive": reply}
    )  # fmt: skip


def _says(message_id: str, text: str) -> dict[str, Any]:
    return webhook(
        {"id": message_id, "from": PHONE.address, "from_user_id": PHONE.key, "type": "text",
         "text": {"body": text}}
    )  # fmt: skip


def test_meta_can_verify_the_webhook_and_nobody_else_can_post(
    api: tuple[TestClient, FakeMeta],
) -> None:
    client, meta = api
    ask = {"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "42"}
    good = client.get("/api/v1/webhooks/whatsapp", params=ask)
    assert (good.status_code, good.text) == (200, "42")
    bad = client.get("/api/v1/webhooks/whatsapp", params=ask | {"hub.verify_token": "no"})
    assert bad.status_code == 403
    assert _post(client, _says("w0", "hi"), secret="wrong") == 403 and meta.sent == []


def test_hr_links_and_settles_a_pan_mismatch_from_whatsapp(
    world: World,  # noqa: F811
    api: tuple[TestClient, FakeMeta],
) -> None:
    client, meta = api
    auth = {"Authorization": f"Bearer {issue_token(HR, world.service.services.config)}"}
    apps = {a["app"]: a for a in client.get("/api/v1/chat-apps", headers=auth).json()}
    assert apps["whatsapp"]["ready"] and not apps["whatsapp"]["linked"]
    assert not apps["discord"]["ready"]
    assert client.post("/api/v1/chat-apps/discord/code", headers=auth).status_code == 409
    issued = client.post("/api/v1/chat-apps/whatsapp/code", headers=auth).json()
    assert issued["open_url"].startswith("https://wa.me/15550001111?text=link%20")

    assert _post(client, _says("w1", f"link {issued['code']}")) == 200
    assert "connected as" in meta.sent[-1][1]["text"]["body"]
    assert _post(client, _says("w2", "inbox")) == 200
    task_id = _conflict_id(world)
    card = next(x for _, x in meta.sent if task_id in json.dumps(x) and x["type"] == "interactive")
    shown = card["interactive"]["body"]["text"]
    with world.sessions() as s:
        run = s.get(m.WorkflowRun, world.run_id)
        assert run is not None and f"About: {run.context['subject_label']}" in shown
    assert "name on the PAN card" in shown and "Check the joiner's details" in shown
    assert "cross_check" not in shown and "pan.name" not in shown  # Relay's own names

    # Overriding needs a reason, so nothing happens until one is sent, or it is called off.
    assert _post(client, _press("w3", task_id, "override")) == 200
    assert "cancel" in meta.sent[-1][1]["text"]["body"]
    _post(client, _says("w4", "cancel"))
    assert "Nothing was decided" in meta.sent[-1][1]["text"]["body"]
    _post(client, _press("w5", task_id, "override"))
    _post(client, _says("w6", "Middle name was dropped"))
    assert "Recorded: Override" in meta.sent[-1][1]["text"]["body"]
    count = len(meta.sent)
    assert _post(client, _press("w5", task_id, "override")) == 200  # Meta repeats a webhook
    assert len(meta.sent) == count
    with world.sessions() as s:
        task = s.get(m.HumanTask, uuid.UUID(task_id))
        assert task is not None and task.status is m.HumanTaskStatus.DECIDED
        assert task.decided_by == _user(world, HR).id
        assert task.reason == "Middle name was dropped"
    assert client.delete("/api/v1/chat-apps/whatsapp", headers=auth).status_code == 204
    assert _service(world).receive(PHONE, "inbox") == [HOW_TO_LINK]


def test_reminders_reach_the_team_and_stop_when_the_step_ends(world: World) -> None:  # noqa: F811
    service = _linked(world)
    with world.sessions.begin() as s:
        step = s.scalar(
            select(m.StepRun).where(
                m.StepRun.run_id == world.run_id,
                m.StepRun.status.not_in(
                    (m.StepStatus.SUCCEEDED, m.StepStatus.FAILED, m.StepStatus.SKIPPED)
                ),
            )
        )
        assert step is not None
        step_id = step.id
        from relay.core.audit.writer import AuditEntry, append_event

        append_event(
            s,
            AuditEntry(
                actor_type=m.ActorType.SYSTEM,
                actor_id="system:engine",
                action="sla.reminder",
                run_id=world.run_id,
                step_run_id=step_id,
                data={"team": "hr_ops"},
            ),
        )
    reminders = [x for x in service.outbox() if x.refs[0].startswith("reminder:")]
    assert len(reminders) == 1 and "Reminder" in str(reminders[0].content)
    service.mark_sent(reminders[0])
    assert not [x for x in service.outbox() if x.refs[0].startswith("reminder:")]
