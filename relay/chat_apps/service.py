"""What Relay says and does in a chat app, whichever app it is (docs/chat-apps.md).

Every message comes from an account linked by a one-time code, and every decision goes through the
same checks as the console. Sensitive tasks are refused here, not just drawn without buttons.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, String, cast, exists, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from relay.api import chat
from relay.api import task_decisions as decisions
from relay.api.deps import ApiServices, Authorizer
from relay.api.ratelimit import SlidingWindowLimiter
from relay.chat_apps import accounts
from relay.chat_apps.accounts import App, Sender
from relay.chat_apps.cards import Card, Cards, label
from relay.db import models as m
from relay.models.pii_gateway import PiiGateway

log = logging.getLogger(__name__)

Content = str | Card
_OPEN = (m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)
_STEP_ENDED = (m.StepStatus.SUCCEEDED, m.StepStatus.FAILED, m.StepStatus.SKIPPED)
_MAX_TEXT = 2000
_AT_ONCE = 3  # more new cards than this arrive as one line instead
_INBOX = 5
_REASON_LIFETIME = timedelta(minutes=10)
_BACK_OFF = timedelta(minutes=10)
_CONFIDENTIAL = re.compile(r"^\s*(?:confidential|private)\s*[:,-]\s*(?=\S)", re.I)

HOW_TO_LINK = (
    "Hello, this is Relay. I don't know this account yet.\n"
    "Sign in to Relay on the web, open Chat apps, choose Connect and send me the code you get."
)
HELP = (
    "You can:\n"
    "• ask a question, such as: What is my notice period?\n"
    "• send inbox to see what is waiting for you\n"
    "• start a message with confidential: to reach a named person in HR, without AI reading it\n"
    "• send disconnect to stop using Relay here\n"
    "Please don't send ID numbers or documents here."
)
HELP_WORDS = ("help", "hi", "hello", "hey", "start", "menu")
INBOX_WORDS = ("inbox", "tasks", "my tasks")
LEAVE_WORDS = ("disconnect", "unlink", "stop", "unsubscribe")
NO_FILES = "I can't take files here. Please use the upload link Relay sent you."


@dataclass(frozen=True)
class Outcome:
    """What pressing a button led to."""

    kind: Literal["ready", "decided", "needs_reason", "refused"]
    text: str
    title: str = ""


@dataclass(frozen=True)
class Outgoing:
    """Something to send to one linked account. `refs` are remembered so it is sent once."""

    account_id: uuid.UUID
    address: str
    refs: tuple[str, ...]
    content: Content


def _mine(user: m.User) -> ColumnElement[bool]:
    return (
        m.HumanTask.status.in_(_OPEN)
        & m.HumanTask.assignee_role.in_(user.roles)
        & or_(m.HumanTask.assignee_user_id.is_(None), m.HumanTask.assignee_user_id == user.id)
    )


def waiting_for(session: Session, user: m.User) -> list[m.HumanTask]:
    """The open tasks this person can decide, most urgent first."""
    return list(
        session.scalars(
            select(m.HumanTask)
            .where(_mine(user))
            .order_by(m.HumanTask.sla_due_at.asc().nulls_last(), m.HumanTask.created_at)
        )
    )


def split_confidential(text: str) -> tuple[str, bool]:
    """The message without a leading `confidential:`, and whether it had one."""
    found = _CONFIDENTIAL.match(text)
    return (text[found.end() :], True) if found else (text, False)


class ChatApps:
    """Relay's side of one chat app."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        services: ApiServices,
        app: App,
        console_url: str,
        gateway: PiiGateway | None = None,
    ) -> None:
        """Bind the database, the API's services and the app this instance speaks for."""
        self.sessions, self.services, self.app = sessions, services, app
        self.gateway = gateway or PiiGateway()
        self.cards = Cards(services.policy, console_url, self.gateway)
        self._strangers = SlidingWindowLimiter(limit=5, window_seconds=600)
        self._people = SlidingWindowLimiter(limit=30, window_seconds=60)
        self._quiet_until: dict[uuid.UUID, datetime] = {}

    # ------------------------------------------------------------ incoming messages

    def receive(self, sender: Sender, text: str) -> list[Content]:
        """Answer one message. Nothing at all goes back to a stranger who keeps writing."""
        now = self.services.clock()
        with self.sessions() as s:
            account, user = self._person(s, sender)
            if account is None or user is None:
                answer = self._stranger(s, sender, text, now)
                s.commit()
                return answer
            account.last_inbound_at, account.address = now, sender.address
            pending, account.pending = account.pending, None
            s.commit()
            if not self._people.allow(str(user.id)):
                return ["That's a lot of messages at once. Please try again in a minute."]
            word = text.strip().lower().rstrip("!.")
            if pending is not None and datetime.fromisoformat(pending["until"]) > now:
                if word in ("cancel", "stop"):
                    return ["Cancelled. Nothing was decided."]
                done = self.decide(sender, pending["task_id"], pending["option"], text)
                return [done.text]
            return self._command(s, user, word) or self._chat(s, user, text, now)

    def _person(
        self, session: Session, sender: Sender
    ) -> tuple[m.ChatAccount | None, m.User | None]:
        """The linked account and its user. Someone who has left is disconnected on the spot."""
        account = accounts.account_of(session, self.app, sender)
        if account is None:
            return None, None
        user = session.get(m.User, account.user_id)
        if user is None or accounts.has_left(session, user):
            if user is not None:
                accounts.unlink(session, self.app, user)
                session.commit()
            return None, None
        return account, user

    def _stranger(
        self, session: Session, sender: Sender, text: str, now: datetime
    ) -> list[Content]:
        if not self._strangers.allow(sender.key):
            return []
        code = accounts.code_in(text)
        if code is None:
            return [HOW_TO_LINK]
        try:
            user = accounts.link(session, self.app, sender, code, now)
        except accounts.LinkRefused as exc:
            session.rollback()
            return [str(exc)]
        waiting = len(waiting_for(session, user))
        note = f"{waiting} thing(s) already wait for you: send inbox.\n" if waiting else ""
        return [f"You're connected as {user.display_name}.\n{note}{HELP}"]

    def _command(self, session: Session, user: m.User, word: str) -> list[Content]:
        if word in HELP_WORDS:
            return [HELP]
        if word in INBOX_WORDS:
            return self._inbox(session, user)
        if word in LEAVE_WORDS:
            accounts.unlink(session, self.app, user)
            session.commit()
            return ["Disconnected. Relay will not message you here again."]
        return []

    def _inbox(self, session: Session, user: m.User) -> list[Content]:
        waiting = waiting_for(session, user)
        if not waiting:
            return ["Nothing is waiting for you."]
        shown = waiting[:_INBOX]
        more = f" Here are the first {len(shown)}." if len(waiting) > len(shown) else ""
        head = f"{len(waiting)} thing(s) waiting for you.{more}"
        return [head, *(self.cards.card(session, task) for task in shown)]

    def _chat(self, session: Session, user: m.User, text: str, now: datetime) -> list[Content]:
        if len(text) > _MAX_TEXT:
            return ["That message is too long for me. Please keep it under 2,000 characters."]
        intake, helpdesk = self.services.intake, self.services.helpdesk
        if intake is None or helpdesk is None:
            return ["Chat is not available right now."]
        auth = Authorizer(session=session, user=user, policy=self.services.policy)
        if auth.check("chat.send").effect != "ALLOW":
            return ["Your role can't ask questions here. Send inbox to see what waits for you."]
        words, private = split_confidential(text)
        # No engine is passed, so "I want to resign" goes to HR as a message. Starting a
        # resignation is a decision about someone's job, so it needs the website.
        reply = chat.handle_message(
            session,
            user,
            words,
            intake,
            helpdesk,
            self.gateway,
            channel=self.app,
            now=now,
            confidential=private,
        )
        session.commit()
        sources = [c.get("source") or c.get("title") for c in reply.citations]
        return ["\n".join([reply.reply, *(f"Source: {x}" for x in sources if x)])]

    # ------------------------------------------------------------ decisions

    def check(self, sender: Sender, task_id: str, option: str) -> Outcome:
        """Whether this person may choose `option` here, and whether they must say why."""
        with self.sessions() as s:
            _, user = self._person(s, sender)
            if user is None:
                return Outcome("refused", HOW_TO_LINK)
            try:
                task = s.get(m.HumanTask, uuid.UUID(task_id))
            except ValueError:
                task = None
            if task is None:
                return Outcome("refused", "That task no longer exists.")
            if self.cards.website_only(s, task) is not None:
                return Outcome(
                    "refused", f"This one is decided on the website: {self.cards.task_url(task)}"
                )
            if not decisions.can_decide(task, user):
                return Outcome("refused", "This one is not yours to decide.")
            if task.status not in _OPEN:
                return Outcome("refused", "This has already been decided.")
            title = self.cards.card(s, task).heading
            if option not in task.options:
                return Outcome("refused", "That choice is no longer offered.", title)
            if decisions.reason_required(task, option):
                return Outcome("needs_reason", f"Why {label(option).lower()}?", title)
            return Outcome("ready", "", title)

    def decide(self, sender: Sender, task_id: str, option: str, reason: str = "") -> Outcome:
        """Record the decision as the linked user, with every check the console applies."""
        checked = self.check(sender, task_id, option)
        if checked.kind == "refused":
            return checked
        with self.sessions() as s:
            _, user = self._person(s, sender)
            if user is None:
                return Outcome("refused", HOW_TO_LINK)
            auth = Authorizer(session=s, user=user, policy=self.services.policy)
            try:
                decisions.decide_task(
                    auth, self.services.engine, uuid.UUID(task_id), option, reason
                )
                s.commit()
            except decisions.TaskNotFound:
                return Outcome("refused", "That task no longer exists.", checked.title)
            except decisions.TaskConflict:
                return Outcome("refused", "This has already been decided.", checked.title)
            except (decisions.TaskRefused, decisions.InvalidDecision) as exc:
                return Outcome("refused", f"Not recorded. {exc}", checked.title)
            except decisions.EngineUnavailable:
                return Outcome(
                    "refused", "Not recorded. Relay is busy; please try again.", checked.title
                )
            return Outcome(
                "decided", f"Recorded: {label(option)}, by {user.display_name}.", checked.title
            )

    def press(self, sender: Sender, task_id: str, option: str) -> Outcome:
        """A button press in an app without forms: the next message is the reason, if one is needed."""
        now = self.services.clock()
        with self.sessions.begin() as s:
            account = accounts.account_of(s, self.app, sender)
            if account is not None:
                account.last_inbound_at, account.address = now, sender.address
                account.pending = None
        found = self.check(sender, task_id, option)
        if found.kind == "ready":
            return self.decide(sender, task_id, option)
        if found.kind == "needs_reason":
            with self.sessions.begin() as s:
                account = accounts.account_of(s, self.app, sender)
                assert account is not None
                account.pending = {
                    "task_id": task_id,
                    "option": option,
                    "until": (now + _REASON_LIFETIME).isoformat(),
                }
            return Outcome(
                "needs_reason",
                f"{found.title}\n{found.text} Send the reason as your next message, or cancel.",
                found.title,
            )
        return found

    # ------------------------------------------------------------ outgoing

    def outbox(self) -> list[Outgoing]:
        """New tasks and reminders for every linked account, since it was linked.

        Someone who has left is disconnected here, so their number is not kept after the job ends.
        """
        out: list[Outgoing] = []
        with self.sessions() as s:
            linked = s.scalars(select(m.ChatAccount).where(m.ChatAccount.app == self.app)).all()
            for account in linked:
                user = s.get(m.User, account.user_id)
                if user is None:
                    continue
                if accounts.has_left(s, user):
                    accounts.unlink(s, self.app, user)
                    continue
                out += self._new_tasks(s, account, user) + self._reminders(s, account, user)
            s.commit()
        return out

    @staticmethod
    def _unsent(account: m.ChatAccount, ref: ColumnElement[str]) -> ColumnElement[bool]:
        return ~exists().where(m.ChatDelivery.account_id == account.id, m.ChatDelivery.ref == ref)

    def _new_tasks(self, s: Session, account: m.ChatAccount, user: m.User) -> list[Outgoing]:
        # A task opened a moment ago may still be waiting for the analyst's summary.
        settled = or_(
            m.HumanTask.context_packet["analysis_pending"].as_boolean().is_not(True),
            m.HumanTask.created_at < func.now() - timedelta(minutes=1),
        )
        ref = func.concat("task:", cast(m.HumanTask.id, String))
        tasks = s.scalars(
            select(m.HumanTask)
            .where(
                _mine(user),
                settled,
                m.HumanTask.created_at >= account.created_at,
                self._unsent(account, ref),
            )
            .order_by(m.HumanTask.created_at)
        ).all()
        refs = tuple(f"task:{task.id}" for task in tasks)
        if len(tasks) > _AT_ONCE:
            text = f"{len(tasks)} new things are waiting for you. Send inbox to see them."
            return [Outgoing(account.id, account.address, refs, text)]
        return [
            Outgoing(account.id, account.address, (one,), self.cards.card(s, task))
            for one, task in zip(refs, tasks, strict=True)
        ]

    def _reminders(self, s: Session, account: m.ChatAccount, user: m.User) -> list[Outgoing]:
        ref = func.concat("reminder:", cast(m.AuditEvent.seq, String))
        events = s.scalars(
            select(m.AuditEvent)
            .join(m.StepRun, m.StepRun.id == m.AuditEvent.step_run_id)
            .where(
                m.AuditEvent.action == "sla.reminder",
                m.AuditEvent.created_at >= account.created_at,
                m.AuditEvent.created_at >= func.now() - timedelta(days=1),
                m.StepRun.status.not_in(_STEP_ENDED),
                self._unsent(account, ref),
            )
            .order_by(m.AuditEvent.seq)
        ).all()
        out = []
        for event in events:
            text = self._reminder_text(s, event, user)
            if text is not None:
                refs = (f"reminder:{event.seq}",)
                out.append(Outgoing(account.id, account.address, refs, text))
        return out

    def _reminder_text(self, s: Session, event: m.AuditEvent, user: m.User) -> str | None:
        """The reminder, if it is for this person: whoever can decide it, else the step's team."""
        task = s.scalar(
            select(m.HumanTask)
            .where(m.HumanTask.step_run_id == event.step_run_id, m.HumanTask.status.in_(_OPEN))
            .order_by(m.HumanTask.created_at)
            .limit(1)
        )
        if task is not None:
            if not decisions.can_decide(task, user):
                return None
            card = self.cards.card(s, task)
            return f"Reminder: {card.heading}\n{card.url}"
        if str((event.data or {}).get("team") or "hr_ops") not in user.roles:
            return None
        step = s.get(m.StepRun, event.step_run_id)
        return f"Reminder: {label(step.step_id) if step else 'a step'} is still waiting."

    def mark_sent(self, item: Outgoing) -> None:
        """Remember what was sent."""
        with self.sessions.begin() as s:
            if s.get(m.ChatAccount, item.account_id) is None:
                return  # disconnected in the meantime
            s.add_all(m.ChatDelivery(account_id=item.account_id, ref=ref) for ref in item.refs)

    def rested(self, account_id: uuid.UUID) -> bool:
        """False for a while after a failed send, so an unreachable person is not retried nonstop."""
        until = self._quiet_until.get(account_id)
        return until is None or until <= self.services.clock()

    def rest(self, account_id: uuid.UUID) -> None:
        """Leave an account alone for a while after a failed send."""
        self._quiet_until[account_id] = self.services.clock() + _BACK_OFF

    def deliver(self, send: Callable[[str, Content], Any]) -> int:
        """Send everything waiting with `send(address, content)`; returns how many went out."""
        sent = 0
        for item in self.outbox():
            if not self.rested(item.account_id):
                continue
            try:
                send(item.address, item.content)
            except Exception as exc:  # one unreachable person must not hold up the others
                log.warning("%s: could not send (%s)", self.app, type(exc).__name__)
                self.rest(item.account_id)
                continue
            self.mark_sent(item)
            sent += 1
        return sent
