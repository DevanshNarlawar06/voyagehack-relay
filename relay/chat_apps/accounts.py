"""Which Relay user is behind a chat account.

A person proves both ends: they are signed in to Relay when they ask for a code, and they send that
code from the chat account. Codes are single use, last ten minutes and are stored only as a hash.
Account ids and phone numbers are looked up by a keyed hash and stored encrypted.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, get_args

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from relay.core.audit.writer import AuditEntry, append_event
from relay.db import models as m
from relay.db.crypto import keyed_hash

App = Literal["slack", "discord", "whatsapp"]
APPS: tuple[App, ...] = get_args(App)
CODE_LIFETIME = timedelta(minutes=10)
# No 0/O, 1/I/L or U, so a code is easy to read out and type.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
_CODE = re.compile(rf"^\s*(?:link\s+)?([{_ALPHABET}]{{4}})[\s-]?([{_ALPHABET}]{{4}})\s*$", re.I)


@dataclass(frozen=True)
class Sender:
    """Whoever wrote to Relay: `key` identifies the account, `address` is where to answer it."""

    key: str
    address: str


class LinkRefused(Exception):
    """The code cannot be used. The message is safe to show."""


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def code_in(text: str) -> str | None:
    """The link code in a message such as `link ABCD-2345`, or None."""
    found = _CODE.match(text)
    return (found.group(1) + found.group(2)).upper() if found else None


def issue_code(session: Session, user: m.User, app: App, now: datetime) -> tuple[str, datetime]:
    """A fresh code for `user`. Any earlier code of theirs for this app stops working."""
    session.execute(
        delete(m.ChatLinkCode).where(m.ChatLinkCode.user_id == user.id, m.ChatLinkCode.app == app)
    )
    code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    expires = now + CODE_LIFETIME
    session.add(m.ChatLinkCode(app=app, user_id=user.id, code_hash=_hash(code), expires_at=expires))
    session.flush()
    return f"{code[:4]}-{code[4:]}", expires


def _claim_code(session: Session, app: App, code: str, now: datetime) -> m.User:
    row = session.scalar(
        select(m.ChatLinkCode)
        .where(m.ChatLinkCode.app == app, m.ChatLinkCode.code_hash == _hash(code))
        .with_for_update()
    )
    if row is None or row.expires_at <= now:
        raise LinkRefused("That code doesn't work or has expired. Get a new one in Relay.")
    user = session.get(m.User, row.user_id)
    assert user is not None
    session.delete(row)
    return user


def link(session: Session, app: App, sender: Sender, code: str, now: datetime) -> m.User:
    """Connect `sender` to the user the code was issued to, replacing their earlier account."""
    user = _claim_code(session, app, code, now)
    if has_left(session, user):
        raise LinkRefused("This Relay account is no longer active.")
    if app == "slack":
        taken = session.scalar(select(m.User).where(m.User.slack_user_id == sender.key))
        if taken is not None and taken.id != user.id:
            raise LinkRefused("This account is already connected to someone else in Relay.")
        user.slack_user_id = sender.key
    else:
        held = account_of(session, app, sender)
        if held is not None and held.user_id != user.id:
            raise LinkRefused("This account is already connected to someone else in Relay.")
        _forget(session, app, user)
        session.add(
            m.ChatAccount(
                app=app,
                user_id=user.id,
                account_hash=keyed_hash(f"{app}:{sender.key}"),
                address=sender.address,
                last_inbound_at=now,
            )
        )
    session.flush()
    _record(session, user, "chat_app.linked", app)
    return user


def unlink(session: Session, app: App, user: m.User) -> bool:
    """Disconnect the user's account and forget its address. False if none was connected."""
    if app == "slack":
        had = user.slack_user_id is not None
        user.slack_user_id = None
    else:
        had = _forget(session, app, user)
    session.execute(
        delete(m.ChatLinkCode).where(m.ChatLinkCode.user_id == user.id, m.ChatLinkCode.app == app)
    )
    session.flush()
    if had:
        _record(session, user, "chat_app.unlinked", app)
    return had


def _forget(session: Session, app: App, user: m.User) -> bool:
    row = session.scalar(
        select(m.ChatAccount).where(m.ChatAccount.app == app, m.ChatAccount.user_id == user.id)
    )
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True


def account_of(session: Session, app: App, sender: Sender) -> m.ChatAccount | None:
    """The linked account behind `sender`, or None."""
    return session.scalar(
        select(m.ChatAccount).where(
            m.ChatAccount.app == app,
            m.ChatAccount.account_hash == keyed_hash(f"{app}:{sender.key}"),
        )
    )


def has_left(session: Session, user: m.User) -> bool:
    """True once the person's employment has ended: a linked phone must not outlive the job."""
    if user.person_id is None:
        return False
    states = session.scalars(
        select(m.Employee.state).where(m.Employee.person_id == user.person_id)
    ).all()
    return bool(states) and all(state is m.EmployeeState.EXITED for state in states)


def same(a: str, b: str) -> bool:
    """Compare two secrets in constant time."""
    return hmac.compare_digest(a.encode(), b.encode())


def _record(session: Session, user: m.User, action: str, app: App) -> None:
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{user.email}",
            action=action,
            data={"app": app},
        ),
    )
