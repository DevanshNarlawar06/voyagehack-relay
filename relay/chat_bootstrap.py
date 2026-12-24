"""Wires the chat apps to the API and the command line: the part of the composition root that knows
both `relay.chat_apps` and the WhatsApp connector.

`relay discord` runs the Discord bot. `relay whatsapp` sends what is waiting on WhatsApp; incoming
WhatsApp messages arrive at the API's webhook. Set RELAY_CHAT_APPS_IN_API=true to run these and
Slack inside the API process instead, for hosts that allow only one.
"""

from __future__ import annotations

import logging
import threading

import typer
from fastapi import FastAPI

from relay.api.deps import ApiServices
from relay.chat_apps.service import ChatApps
from relay.chat_apps.settings import ChatAppSettings
from relay.chat_apps.whatsapp import WhatsAppBot
from relay.db.session import session_factory

log = logging.getLogger(__name__)


def build_whatsapp(services: ApiServices, settings: ChatAppSettings) -> WhatsAppBot | None:
    """The WhatsApp side, or None until every key is set."""
    if not settings.whatsapp_ready:
        return None
    from relay.connectors.whatsapp import WhatsAppClient

    return WhatsAppBot(
        ChatApps(session_factory(), services, "whatsapp", settings.relay_console_origin),
        WhatsAppClient(settings.whatsapp_access_token, settings.whatsapp_phone_number_id),
        phone_number_id=settings.whatsapp_phone_number_id,
        app_secret=settings.whatsapp_app_secret,
        verify_token=settings.whatsapp_verify_token,
        template=settings.whatsapp_template,
        template_language=settings.whatsapp_template_language,
    )


def _run_discord(services: ApiServices, settings: ChatAppSettings) -> None:
    from relay.chat_apps.discord_app import RelayBot

    service = ChatApps(session_factory(), services, "discord", settings.relay_console_origin)
    RelayBot(service).run(settings.discord_bot_token, log_handler=None)


def _run_slack(services: ApiServices, settings: ChatAppSettings) -> None:
    from relay.slack import app as slack_app
    from relay.slack.service import SlackService

    slack_app.run(
        SlackService(session_factory(), services),
        bot_token=settings.slack_bot_token,
        app_token=settings.slack_app_token,
    )


def attach_chat_apps(app: FastAPI) -> FastAPI:
    """Give the API its WhatsApp webhook and, on a small host, run the senders on threads."""
    settings, services = ChatAppSettings(), app.state.services
    bot = build_whatsapp(services, settings)
    app.state.whatsapp = bot
    if settings.relay_chat_apps_in_api:
        if bot is not None:
            _in_background("relay-whatsapp", bot.run, threading.Event())
        if settings.ready("slack"):
            _in_background("relay-slack", _run_slack, services, settings)
        if settings.discord_bot_token:
            _in_background("relay-discord", _run_discord, services, settings)
    return app


def _in_background(name: str, target: object, *args: object) -> None:
    assert callable(target)

    def guarded() -> None:
        try:
            target(*args)
        except Exception as exc:  # a wrong token must not take the API down
            log.error("%s stopped (%s)", name, type(exc).__name__)

    threading.Thread(target=guarded, name=name, daemon=True).start()


def add_commands(cli: typer.Typer) -> None:
    """Add `relay discord` and `relay whatsapp`."""

    def _services() -> ApiServices:
        from relay.bootstrap import build_engine, default_services

        return default_services(engine=build_engine())

    @cli.command()
    def discord() -> None:
        """Run the Discord bot: direct messages, cards and reminders. Run a worker alongside it."""
        settings = ChatAppSettings()
        if not settings.discord_bot_token:
            typer.echo("Set DISCORD_BOT_TOKEN first (docs/chat-apps.md).", err=True)
            raise typer.Exit(2)
        typer.echo("discord bot running")
        _run_discord(_services(), settings)

    @cli.command()
    def whatsapp() -> None:
        """Send waiting cards and reminders on WhatsApp. The API receives the incoming messages."""
        settings = ChatAppSettings()
        bot = build_whatsapp(_services(), settings) if settings.whatsapp_ready else None
        if bot is None:
            typer.echo("Set the WHATSAPP_ keys first (docs/chat-apps.md).", err=True)
            raise typer.Exit(2)
        typer.echo("whatsapp sender running")
        bot.run(threading.Event())
