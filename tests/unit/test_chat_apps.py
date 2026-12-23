"""The WhatsApp and Discord adapters without a network: reading, drawing, signing and sending."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from relay.chat_apps.accounts import Sender, code_in
from relay.chat_apps.cards import Card
from relay.chat_apps.discord_app import DecideButton, ReasonForm, RelayBot, draw
from relay.chat_apps.service import Outcome
from relay.chat_apps.whatsapp import WindowClosed, read_webhook, render, signed_by_meta
from relay.connectors.whatsapp import WhatsAppClient, WhatsAppError

TASK = "0e6a5b7e-4103-4e44-8608-456a204da3d5"
URL = f"https://relay.test/inbox?task={TASK}"


def _card(*options: str, body: str = "One word differs.") -> Card:
    return Card(TASK, "PAN name does not match", body, options, URL)


def webhook(*messages: dict[str, Any], number: str = "111") -> dict[str, Any]:
    value = {"metadata": {"phone_number_id": number}, "messages": list(messages)}
    return {"entry": [{"changes": [{"field": "messages", "value": value}]}]}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("link ABCD-2345", "ABCD2345"),
        ("LINK abcd2345", "ABCD2345"),
        ("ABCD 2345", "ABCD2345"),
        ("what is my notice period?", None),
        ("link", None),
        ("ABCD-2345 please", None),
    ],
)
def test_a_link_code_is_recognised_however_it_is_typed(text: str, code: str | None) -> None:
    assert code_in(text) == code


def test_up_to_three_short_choices_are_buttons_and_the_rest_a_list() -> None:
    few = render(_card("accept_document_name", "request_new_document", "reject"))["interactive"]
    assert few["type"] == "button"
    assert [b["reply"]["id"] for b in few["action"]["buttons"]] == [
        f"{TASK}:accept_document_name",
        f"{TASK}:request_new_document",
        f"{TASK}:reject",
    ]
    for card in (_card("a", "b", "c", "d"), _card("ask_the_joiner_for_a_better_photo")):
        many = render(card)["interactive"]
        assert many["type"] == "list"
        rows = many["action"]["sections"][0]["rows"]
        assert all(len(row["title"]) <= 24 for row in rows)


def test_a_card_with_no_choices_is_text_with_the_link() -> None:
    message = render(_card())
    assert message["type"] == "text" and message["text"]["body"].endswith(URL)


def test_a_long_card_keeps_its_link_within_whatsapps_limit() -> None:
    body = render(_card("accept", body="x" * 3000))["interactive"]["body"]["text"]
    assert len(body) <= 1024 and body.endswith(URL)


def test_webhooks_are_read_for_our_number_only() -> None:
    text = {
        "id": "m1",
        "from": "919",
        "from_user_id": "IN.1",
        "type": "text",
        "text": {"body": "hi"},
    }
    press = {
        "id": "m2",
        "from_user_id": "IN.1",
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": f"{TASK}:reject"}},
    }
    image = {"id": "m3", "from": "919", "type": "image"}
    read = list(read_webhook(webhook(text, press, image), "111"))
    assert read[0].sender == Sender(key="IN.1", address="919") and read[0].text == "hi"
    assert read[1].sender.address == "IN.1"  # the number is hidden, so answer the id
    assert read[1].choice == (TASK, "reject")
    assert read[2].text is None and read[2].choice is None
    assert list(read_webhook(webhook(text, number="222"), "111")) == []
    for junk in (None, [], {}, {"entry": "x"}, {"entry": [{"changes": [{"value": None}]}]}):
        assert list(read_webhook(junk, "111")) == []


def test_only_a_body_signed_with_our_secret_is_accepted() -> None:
    good = "sha256=" + hmac.new(b"s3", b"{}", hashlib.sha256).hexdigest()
    assert signed_by_meta(b"{}", good, "s3")
    assert not signed_by_meta(b"{ }", good, "s3")
    assert not signed_by_meta(b"{}", None, "s3")
    unset = "sha256=" + hmac.new(b"", b"{}", hashlib.sha256).hexdigest()
    assert not signed_by_meta(b"{}", unset, "")


def test_the_client_addresses_numbers_and_ids_and_reads_errors() -> None:
    seen: list[dict[str, Any]] = []
    reply = httpx.Response(200, json={})

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/111/messages")
        assert request.headers["Authorization"] == "Bearer token"
        seen.append(json.loads(request.content))
        return reply

    client = WhatsAppClient("token", "111", transport=httpx.MockTransport(answer))
    client.send("919800000001", render("hello"))
    client.send("IN.1349", render("hello"))
    assert seen[0]["to"] == "919800000001" and "recipient" not in seen[0]
    assert seen[1]["recipient"] == "IN.1349" and "to" not in seen[1]
    reply = httpx.Response(400, json={"error": {"code": 131047}})
    with pytest.raises(WindowClosed):
        client.send("919800000001", render("hello"))
    reply = httpx.Response(401, json={"error": {"code": 190}})
    with pytest.raises(WhatsAppError) as failed:
        client.send("919800000001", render("hello"))
    assert "919800000001" not in str(failed.value)


def _interaction(service: Any) -> Any:
    return SimpleNamespace(
        client=SimpleNamespace(service=service),
        user=SimpleNamespace(id=42),
        response=AsyncMock(),
        followup=AsyncMock(),
        edit_original_response=AsyncMock(),
    )


def test_a_discord_card_has_a_button_per_choice_and_a_link() -> None:
    async def check() -> None:
        drawn = draw(_card("accept_document_name", "reject", body="*bold* @everyone"))
        ids = [getattr(child, "custom_id", None) for child in drawn["view"].children]
        assert ids[:2] == [f"relay:{TASK}:accept_document_name", f"relay:{TASK}:reject"]
        assert drawn["view"].children[-1].url == URL
        assert "\\*bold\\*" in drawn["embed"].description
        assert draw("hello") == {"content": "hello"}

    asyncio.run(check())


@pytest.mark.parametrize("kind", ["ready", "needs_reason", "refused"])
def test_a_discord_button_decides_asks_why_or_refuses(kind: Any) -> None:
    async def check() -> None:
        service = MagicMock()
        service.check.return_value = Outcome(kind, "Not yours.", "PAN name")
        service.decide.return_value = Outcome("decided", "Recorded.", "PAN name")
        interaction = _interaction(service)
        await DecideButton(TASK, "reject").callback(interaction)
        if kind == "ready":
            service.decide.assert_called_once_with(Sender("42", "42"), TASK, "reject", "")
            assert interaction.edit_original_response.await_args.kwargs["view"] is None
        else:
            service.decide.assert_not_called()
        if kind == "needs_reason":
            form = interaction.response.send_modal.await_args.args[0]
            assert isinstance(form, ReasonForm) and form.option == "reject"
        if kind == "refused":
            interaction.response.send_message.assert_awaited_once_with("Not yours.")

    asyncio.run(check())


def test_the_discord_bot_reads_direct_messages_only() -> None:
    async def check() -> None:
        service = MagicMock()
        service.receive.return_value = ["Hello"]
        bot = RelayBot(service)
        assert not bot.intents.message_content and not bot.intents.guild_messages

        def message(**over: Any) -> Any:
            author = SimpleNamespace(id=42, bot=over.get("bot", False))
            channel = SimpleNamespace(send=AsyncMock())
            return SimpleNamespace(
                author=author,
                guild=over.get("guild"),
                content=over.get("content", "hi"),
                channel=channel,
            )

        for ignored in (message(bot=True), message(guild=object())):
            await bot.on_message(ignored)
            ignored.channel.send.assert_not_awaited()
        direct = message()
        await bot.on_message(direct)
        direct.channel.send.assert_awaited_once_with(content="Hello")
        await bot.close()

    asyncio.run(check())


def test_a_small_host_runs_every_app_that_has_its_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from relay import chat_bootstrap

    started: list[str] = []
    monkeypatch.setattr(chat_bootstrap, "_in_background", lambda name, *_: started.append(name))
    monkeypatch.setattr(chat_bootstrap, "build_whatsapp", lambda *_: None)
    keys = {"SLACK_BOT_TOKEN": "x", "SLACK_APP_TOKEN": "x", "DISCORD_BOT_TOKEN": "x"}
    for name, value in keys.items():
        monkeypatch.setenv(name, value)
    app = SimpleNamespace(state=SimpleNamespace(services=None))
    monkeypatch.setenv("RELAY_CHAT_APPS_IN_API", "false")
    chat_bootstrap.attach_chat_apps(app)  # type: ignore[arg-type]
    assert started == []
    monkeypatch.setenv("RELAY_CHAT_APPS_IN_API", "true")
    chat_bootstrap.attach_chat_apps(app)  # type: ignore[arg-type]
    assert started == ["relay-slack", "relay-discord"]
    monkeypatch.setenv("SLACK_APP_TOKEN", "")
    started.clear()
    chat_bootstrap.attach_chat_apps(app)  # type: ignore[arg-type]
    assert started == ["relay-discord"]
