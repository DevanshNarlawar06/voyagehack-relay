"""Real email goes only to addresses that could be real, and never leaks them in an error."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from relay.connectors.base import Connector
from relay.connectors.brevo import BrevoMail, is_real_address, with_mail
from relay.connectors.http import load_connectors
from relay.core.errors import PermanentError, TransientError

BODY = "Welcome to TBO, Ira Menon.\n\nOpen it here:\nhttps://relay.app/join?token=a&b=<1>"


def _mail(status: int, seen: list[httpx.Request]) -> BrevoMail:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"messageId": "<1@brevo>", "id": "mock-1"})

    transport = httpx.MockTransport(answer)
    notify: Connector = load_connectors(transport=transport)["notify"]
    return BrevoMail(notify, "key-1", "hr@tbo.in", transport=transport)


def _send(mail: BrevoMail, recipient: str) -> Any:
    payload = {"recipient": recipient, "body": BODY}
    return asyncio.run(mail.call("slack_dm", payload, idempotency_key="run-1:step"))


def test_made_up_addresses_are_never_emailed() -> None:
    for fake in (
        "a@home.test",
        "a@x.example",
        "a@example.com",
        "U0CFR",
        "a@b",
        "",
        None,
        "a@b.com,c@d.com",
    ):
        assert not is_real_address(fake), fake
    assert is_real_address("ira@gmail.com")
    seen: list[httpx.Request] = []
    _send(_mail(200, seen), "ira@home.test")
    assert [r.url.path for r in seen] == ["/notify/messages"]


def test_a_real_address_gets_one_email_with_a_working_link() -> None:
    seen: list[httpx.Request] = []
    result = _send(_mail(201, seen), "ira@gmail.com")
    assert result.external_id == "<1@brevo>"
    assert [str(r.url) for r in seen] == ["https://api.brevo.com/v3/smtp/email"]
    sent = json.loads(seen[0].content)
    assert seen[0].headers["api-key"] == "key-1"
    assert sent["to"] == [{"email": "ira@gmail.com"}]
    assert sent["subject"] == "Welcome to TBO, Ira Menon"
    assert sent["headers"] == {"Idempotency-Key": "run-1:step"}
    assert 'href="https://relay.app/join?token=a&amp;b=' in sent["htmlContent"]
    assert "<1>" not in sent["htmlContent"]


@pytest.mark.parametrize(
    ("status", "error"), [(503, TransientError), (429, TransientError), (401, PermanentError)]
)
def test_failures_are_classified_without_personal_data(status: int, error: type[Exception]) -> None:
    with pytest.raises(error) as caught:
        _send(_mail(status, []), "ira@gmail.com")
    assert "ira" not in str(caught.value) and "token" not in str(caught.value)


def test_email_is_off_until_it_is_set_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    monkeypatch.setenv("RELAY_EMAIL_FROM", "hr@tbo.in")
    assert not isinstance(with_mail(load_connectors())["notify"], BrevoMail)
    monkeypatch.setenv("BREVO_API_KEY", "key-1")
    assert isinstance(with_mail(load_connectors())["notify"], BrevoMail)
