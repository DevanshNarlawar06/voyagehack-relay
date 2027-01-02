"""Delivers messages to real inboxes through Brevo's web API. Everything else goes to the mock.

Used only when `BREVO_API_KEY` and `RELAY_EMAIL_FROM` are set. A web API, because free hosts block
the ports ordinary email uses. Made-up addresses (`.test` and the like) are never emailed.
"""

from __future__ import annotations

import html
import os
import re
from collections.abc import Mapping
from typing import Any

import httpx

from relay.connectors.base import Connector, ConnectorResult, HealthStatus
from relay.connectors.manifest import OpSpec
from relay.core.errors import PermanentError, TransientError

API_URL = "https://api.brevo.com/v3"
_MESSAGES = ("slack_dm", "email")
_ADDRESS = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")
_RESERVED = re.compile(r"(^|\.)(test|example|invalid|localhost|example\.(com|net|org))$")
_LINK = re.compile(r"https?://[^\s<]+")


def is_real_address(recipient: object) -> bool:
    """Whether this is an email address that could belong to somebody."""
    if not isinstance(recipient, str) or not _ADDRESS.fullmatch(recipient):
        return False
    return _RESERVED.search(recipient.rpartition("@")[2].lower()) is None


def _subject(body: str) -> str:
    first = re.split(r"[.\n]", body.strip(), maxsplit=1)[0].strip()
    if not first or len(first) > 90 or first.lower().startswith(("dear", "hi ", "hello")):
        return "A message from TBO HR"
    return first


def _page(body: str) -> str:
    text = html.escape(body, quote=True)
    text = _LINK.sub(lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>', text)
    return "<p>" + text.replace("\n", "<br>") + "</p>"


class BrevoMail:
    """The notify connector, with real email for real addresses."""

    def __init__(
        self,
        notify: Connector,
        api_key: str,
        sender: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Wrap `notify`. `transport` is injectable for tests."""
        self.name = notify.name
        self._notify = notify
        self._key = api_key
        self._sender = sender
        self._transport = transport

    def ops(self) -> dict[str, OpSpec]:
        """The same operations as the connector it wraps."""
        return self._notify.ops()

    def _ours(self, op: str, payload: Mapping[str, Any]) -> bool:
        return op in _MESSAGES and is_real_address(payload.get("recipient"))

    async def call(
        self, op: str, payload: dict[str, Any], *, idempotency_key: str
    ) -> ConnectorResult:
        """Send an email. Errors never quote the address or the text."""
        if not self._ours(op, payload):
            return await self._notify.call(op, payload, idempotency_key=idempotency_key)
        body = str(payload.get("body") or "")
        message = {
            "sender": {"email": self._sender, "name": "TBO HR"},
            "to": [{"email": payload["recipient"]}],
            "subject": _subject(body),
            "htmlContent": _page(body),
            "textContent": body,
            "headers": {"Idempotency-Key": idempotency_key},
        }
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=15) as client:
                response = await client.post(
                    f"{API_URL}/smtp/email", json=message, headers={"api-key": self._key}
                )
        except httpx.TransportError as exc:
            raise TransientError(f"email: {type(exc).__name__}") from None
        if response.status_code == 429 or response.status_code >= 500:
            raise TransientError(f"email: HTTP {response.status_code}")
        if response.is_error:
            raise PermanentError(f"email: HTTP {response.status_code}")
        sent = response.json().get("messageId")
        return ConnectorResult(external_id=str(sent) if sent else None)

    async def reconcile(
        self, op: str, idempotency_key: str, payload: dict[str, Any]
    ) -> ConnectorResult | None:
        """Brevo has no lookup by our key; it drops a repeat that carries the same key."""
        if self._ours(op, payload):
            return None
        return await self._notify.reconcile(op, idempotency_key, payload)

    async def health(self) -> HealthStatus:
        """The health of the connector it wraps."""
        return await self._notify.health()


def with_mail(connectors: Mapping[str, Connector]) -> dict[str, Connector]:
    """The same connectors, sending real email when it has been set up."""
    found = dict(connectors)
    key, sender = os.environ.get("BREVO_API_KEY"), os.environ.get("RELAY_EMAIL_FROM")
    if key and sender and "notify" in found:
        found["notify"] = BrevoMail(found["notify"], key, sender)
    return found
