"""WhatsApp through Meta's Cloud API: read webhooks, draw cards, respect the 24-hour window.

Relay may write freely for 24 hours after a person's last message. After that only an approved
template goes out: a single line asking them to reply, which opens the window for the real cards.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from relay.chat_apps.accounts import Sender
from relay.chat_apps.cards import Card, label
from relay.chat_apps.service import NO_FILES, ChatApps, Content
from relay.db import models as m

log = logging.getLogger(__name__)
_WINDOW = timedelta(hours=23, minutes=55)
_DAY = timedelta(hours=24)
_MAX_BUTTONS, _MAX_BUTTON = 3, 20
_MAX_ROWS, _MAX_ROW, _MAX_ROW_DETAIL = 10, 24, 72
_MAX_BODY, _MAX_TEXT = 1024, 4096


class WindowClosed(Exception):
    """More than 24 hours since the person wrote: only a template may be sent."""


class Transport(Protocol):
    """Sends one message. `relay.connectors.whatsapp.WhatsAppClient` fits."""

    def send(self, address: str, message: Mapping[str, Any]) -> None:
        """Send `message` to `address`. Raises `WindowClosed` when only a template may go out."""
        ...


@dataclass(frozen=True)
class Inbound:
    """One message from a webhook."""

    id: str
    sender: Sender
    text: str | None = None
    choice: tuple[str, str] | None = None  # (task id, option)


def signed_by_meta(body: bytes, header: str | None, app_secret: str) -> bool:
    """Check `X-Hub-Signature-256` against the raw body."""
    expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(app_secret and header) and hmac.compare_digest(
        expected.encode(), str(header).encode()
    )


def _choice(reply_id: str) -> tuple[str, str] | None:
    task_id, _, option = reply_id.partition(":")
    return (task_id, option) if task_id and option else None


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def read_webhook(payload: Any, phone_number_id: str) -> Iterator[Inbound]:
    """The messages sent to our number. Delivery receipts and anything else are skipped."""
    for entry in _dicts(payload.get("entry") if isinstance(payload, dict) else None):
        for change in _dicts(entry.get("changes")):
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            if (value.get("metadata") or {}).get("phone_number_id") != phone_number_id:
                continue
            for message in _dicts(value.get("messages")):
                inbound = _read_message(message)
                if inbound is not None:
                    yield inbound


def _read_message(message: dict[str, Any]) -> Inbound | None:
    # The business-scoped id is always there; the phone number may be hidden by its owner.
    phone, scoped = message.get("from"), message.get("from_user_id")
    key, message_id = scoped or phone, message.get("id")
    if not key or not message_id:
        return None
    sender = Sender(key=str(key), address=str(phone or scoped))
    kind = message.get("type")
    if kind == "text":
        return Inbound(str(message_id), sender, text=str((message.get("text") or {}).get("body")))
    if kind == "button":  # the quick reply on our template
        return Inbound(str(message_id), sender, text="inbox")
    if kind == "interactive":
        body = message.get("interactive") or {}
        reply = body.get("button_reply") or body.get("list_reply") or {}
        return Inbound(str(message_id), sender, choice=_choice(str(reply.get("id") or "")))
    return Inbound(str(message_id), sender)


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render(content: Content) -> dict[str, Any]:
    """The Cloud API message for a line of text or a card."""
    if isinstance(content, str):
        return _text(content)
    if not content.options or len(content.options) > _MAX_ROWS:
        return _text(f"*{content.title}*\n{content.body}\n{content.url}")
    names = [label(option) for option in content.options]
    ids = [f"{content.task_id}:{option}" for option in content.options]
    if len(names) <= _MAX_BUTTONS and all(len(name) <= _MAX_BUTTON for name in names):
        buttons = [
            {"type": "reply", "reply": {"id": i, "title": n}}
            for i, n in zip(ids, names, strict=True)
        ]
        return _interactive("button", content, _MAX_BODY, {"buttons": buttons})
    rows = [
        {"id": i, "title": _cut(n, _MAX_ROW)}
        | ({"description": _cut(n, _MAX_ROW_DETAIL)} if len(n) > _MAX_ROW else {})
        for i, n in zip(ids, names, strict=True)
    ]
    sections = [{"title": "Choices", "rows": rows}]
    return _interactive("list", content, _MAX_TEXT, {"button": "Choose", "sections": sections})


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": {"preview_url": False, "body": _cut(text, _MAX_TEXT)}}


def _interactive(kind: str, card: Card, limit: int, action: dict[str, Any]) -> dict[str, Any]:
    link = f"\n{card.url}"
    body = _cut(f"*{card.title}*\n{card.body}", limit - len(link)) + link
    return {
        "type": "interactive",
        "interactive": {"type": kind, "body": {"text": body}, "action": action},
    }


class WhatsAppBot:
    """Answers webhooks and sends what is waiting."""

    def __init__(
        self,
        service: ChatApps,
        transport: Transport,
        *,
        phone_number_id: str,
        app_secret: str,
        verify_token: str,
        template: str = "",
        template_language: str = "en",
    ) -> None:
        """Bind the shared service to one WhatsApp number."""
        self.service, self.transport = service, transport
        self.phone_number_id, self.app_secret = phone_number_id, app_secret
        self.verify_token = verify_token
        self.template, self.template_language = template, template_language

    # ------------------------------------------------------------ in

    def handle(self, payload: Any) -> None:
        """Answer every message in a webhook, once each."""
        for inbound in read_webhook(payload, self.phone_number_id):
            if not self._first_time(inbound.id):
                continue
            try:
                answers = self._answer(inbound)
            except Exception:  # never log the message itself
                log.exception("whatsapp: a message could not be handled")
                answers = ["Something went wrong on our side. Please try again."]
            for answer in answers:
                try:
                    self.transport.send(inbound.sender.address, render(answer))
                except Exception as exc:
                    log.warning("whatsapp: could not answer (%s)", type(exc).__name__)
                    break

    def _answer(self, inbound: Inbound) -> list[Content]:
        if inbound.choice is not None:
            outcome = self.service.press(inbound.sender, *inbound.choice)
            return [outcome.text]
        if inbound.text is not None:
            return self.service.receive(inbound.sender, inbound.text)
        return [NO_FILES]

    def _first_time(self, message_id: str) -> bool:
        digest = hashlib.sha256(message_id.encode()).hexdigest()
        with self.service.sessions.begin() as s:
            added = s.scalar(
                insert(m.ChatInbound)
                .values(message_hash=digest)
                .on_conflict_do_nothing()
                .returning(m.ChatInbound.id)
            )
        return added is not None

    # ------------------------------------------------------------ out

    def deliver(self) -> int:
        """Send cards and reminders to open windows, and one nudge a day to closed ones."""
        now = self.service.services.clock()
        sent = 0
        for item in self.service.outbox():
            if not self.service.rested(item.account_id):
                continue
            with self.service.sessions() as s:
                account = s.get(m.ChatAccount, item.account_id)
                last = account.last_inbound_at if account else None
            try:
                if last is None or now - last >= _WINDOW:
                    raise WindowClosed
                self.transport.send(item.address, render(item.content))
            except WindowClosed:
                sent += self._nudge(item.account_id)
                continue
            except Exception as exc:
                log.warning("whatsapp: could not send (%s)", type(exc).__name__)
                self.service.rest(item.account_id)
                continue
            self.service.mark_sent(item)
            sent += 1
        return sent

    def _nudge(self, account_id: Any) -> int:
        """Ask the person to reply, at most once a day. The cards wait until they do."""
        now = self.service.services.clock()
        with self.service.sessions() as s:
            account = s.get(m.ChatAccount, account_id)
            if account is None:
                return 0
            account.last_inbound_at = None  # Meta may close the window before our own clock does
            nudged = account.last_nudge_at is not None and now - account.last_nudge_at < _DAY
            if nudged or not self.template:
                s.commit()
                return 0
            address = account.address
            account.last_nudge_at = now
            s.commit()  # first, so a crash can never lead to a second paid message
        try:
            self.transport.send(
                address,
                {
                    "type": "template",
                    "template": {
                        "name": self.template,
                        "language": {"code": self.template_language},
                    },
                },
            )
        except Exception as exc:
            log.warning("whatsapp: could not send the template (%s)", type(exc).__name__)
            self.service.rest(account_id)
            return 0
        return 1

    def forget_old_ids(self) -> None:
        """Drop message ids Meta will no longer repeat (it stops after seven days)."""
        with self.service.sessions.begin() as s:
            s.execute(
                delete(m.ChatInbound).where(
                    m.ChatInbound.created_at
                    < select(func.now() - timedelta(days=8)).scalar_subquery()
                )
            )

    def run(self, stop: threading.Event, poll_seconds: float = 5.0) -> None:
        """Send what is waiting every few seconds until `stop` is set."""
        passes = 0
        while not stop.wait(poll_seconds):
            try:
                self.deliver()
                if passes % 1000 == 0:
                    self.forget_old_ids()
            except Exception:
                log.exception("whatsapp: sending failed; trying again")
            passes += 1
