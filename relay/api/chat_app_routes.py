"""Connect Slack, Discord or WhatsApp to your Relay account, and Meta's webhook (docs/chat-apps.md)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from relay.api.deps import Auth, Authorizer, Db, Services
from relay.chat_apps import accounts
from relay.chat_apps.accounts import APPS, App
from relay.chat_apps.settings import ChatAppSettings
from relay.chat_apps.whatsapp import WhatsAppBot, signed_by_meta
from relay.db import models as m

router = APIRouter(prefix="/api/v1", tags=["chat apps"])
_MAX_WEBHOOK_BYTES = 3 * 1024 * 1024  # Meta's own limit


class ChatAppOut(BaseModel):
    """One app, and whether the signed-in person has connected it."""

    app: App
    ready: bool  # Relay has the keys it needs
    linked: bool
    open_url: str | None  # where to find Relay in that app


class LinkCodeOut(BaseModel):
    """A one-time code. Show it once; it is a credential."""

    code: str
    expires_at: datetime
    open_url: str | None


def _require(auth: Authorizer) -> None:
    """Anyone who may chat with Relay or decide a task may connect their own account."""
    if auth.check("chat.send").effect != "ALLOW":
        auth.require("tasks.decide")


def _open_url(settings: ChatAppSettings, app: App, code: str | None = None) -> str | None:
    if app == "whatsapp" and settings.whatsapp_number:
        text = f"?text={quote(f'link {code}')}" if code else ""
        return f"https://wa.me/{settings.whatsapp_number}{text}"
    if app == "discord" and settings.discord_invite_url:
        return settings.discord_invite_url
    return None


@router.get("/chat-apps")
def list_chat_apps(auth: Auth, session: Db) -> list[ChatAppOut]:
    """The chat apps, and which of them the signed-in person has connected."""
    _require(auth)
    settings = ChatAppSettings()
    linked = set(
        session.scalars(select(m.ChatAccount.app).where(m.ChatAccount.user_id == auth.user.id))
    )
    if auth.user.slack_user_id:
        linked.add("slack")
    return [
        ChatAppOut(
            app=app,
            ready=settings.ready(app),
            linked=app in linked,
            open_url=_open_url(settings, app),
        )
        for app in APPS
    ]


@router.post("/chat-apps/{app}/code", status_code=status.HTTP_201_CREATED)
def create_link_code(app: App, auth: Auth, session: Db, services: Services) -> LinkCodeOut:
    """A code the signed-in person sends from the chat app to connect it."""
    _require(auth)
    settings = ChatAppSettings()
    if not settings.ready(app):
        raise HTTPException(status.HTTP_409_CONFLICT, "This app has not been set up yet.")
    code, expires_at = accounts.issue_code(session, auth.user, app, services.clock())
    session.commit()
    return LinkCodeOut(code=code, expires_at=expires_at, open_url=_open_url(settings, app, code))


@router.delete("/chat-apps/{app}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(app: App, auth: Auth, session: Db) -> None:
    """Disconnect the signed-in person's account and forget its address."""
    _require(auth)
    accounts.unlink(session, app, auth.user)
    session.commit()


def _bot(request: Request) -> WhatsAppBot:
    bot = getattr(request.app.state, "whatsapp", None)
    if not isinstance(bot, WhatsAppBot):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WhatsApp has not been set up.")
    return bot


@router.get("/webhooks/whatsapp")
def verify_webhook(
    request: Request,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> Response:
    """Meta calls this once, when the webhook address is saved."""
    if mode != "subscribe" or not accounts.same(token, _bot(request).verify_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The verify token does not match.")
    return Response(challenge, media_type="text/plain")


@router.post("/webhooks/whatsapp")
async def receive_webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    """Messages from WhatsApp. Only a body signed with our app secret is read."""
    bot = _bot(request)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > _MAX_WEBHOOK_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too large.")
    if not signed_by_meta(body, request.headers.get("X-Hub-Signature-256"), bot.app_secret):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The signature does not match.")
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The body must be JSON.") from None
    # Answered at once, or Meta sends it again; the work happens after the response.
    background.add_task(bot.handle, payload)
    return {"received": True}
