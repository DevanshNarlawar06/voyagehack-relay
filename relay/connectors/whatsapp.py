"""Sends WhatsApp messages through Meta's Cloud API. Only connectors may make HTTP calls (PRD 6.4)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from relay.chat_apps.whatsapp import WindowClosed

GRAPH_URL = "https://graph.facebook.com/v27.0"
_WINDOW_CLOSED = 131047  # "More than 24 hours have passed since the recipient last replied"


class WhatsAppError(Exception):
    """Meta refused the message. Holds the error code only, never the number or the text."""


class WhatsAppClient:
    """The Cloud API's message endpoint for one phone number."""

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Bind the token and number. `transport` is injectable for tests."""
        self._http = httpx.Client(
            base_url=GRAPH_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
            transport=transport,
        )
        self._path = f"/{phone_number_id}/messages"

    def send(self, address: str, message: Mapping[str, Any]) -> None:
        """Send one message to a phone number or a business-scoped user id."""
        field = "to" if address.lstrip("+").isdigit() else "recipient"
        body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            field: address,
            **message,
        }
        response = self._http.post(self._path, json=body)
        if response.is_success:
            return
        try:
            code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        if code == _WINDOW_CLOSED:
            raise WindowClosed
        raise WhatsAppError(f"HTTP {response.status_code}, code {code}")
