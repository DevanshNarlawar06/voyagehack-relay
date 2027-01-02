"""Sign-ins and the one-time links that open them.

There are no passwords. A person gets a signed link, valid for three days and usable once, and the
audit log records that it was used. The link names a sign-in only; roles are always read from the
database, so taking someone's access away works at once.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from uuid import UUID

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relay.core.audit.writer import AuditEntry, append_event
from relay.db import models as m

OWNER = "owner"
JOINER = "new_joiner"
EMPLOYEE = "employee"
# Roles the Owner can hand out. Managers come from the import, joiners from an approved offer.
INVITABLE = (
    OWNER,
    "hr_admin",
    "hr_ops",
    "approver_offer",
    "approver_finance",
    "approver_it_spend",
    "it_ops",
    "auditor",
    "developer",
)
# Only an Owner hands these out (approvals.yaml: owner_adds_admins).
_OWNER_ONLY = (OWNER, "hr_admin")
LINK_LIFETIME = timedelta(days=3)
JOINED = "team.joined"
_AUDIENCE = "relay-join"


class AccessRefused(ValueError):
    """The change is not possible. The message is safe to show."""


class InvalidJoinLink(AccessRefused):
    """The link is forged, expired or already used."""


def roles_to_give(user: m.User) -> list[str]:
    """The roles this person can choose from when they add someone."""
    return [r for r in INVITABLE if OWNER in user.roles or r not in _OWNER_ONLY]


def team(session: Session) -> list[m.User]:
    """Everyone with a role the Owner can hand out, in name order."""
    users = session.scalars(select(m.User).order_by(m.User.display_name))
    return [u for u in users if set(u.roles) & set(INVITABLE)]


def _record(session: Session, action: str, by: str, user: m.User, **data: object) -> None:
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=by,
            action=action,
            subject_type="user",
            subject_id=str(user.id),
            data=dict(data),
        ),
    )


def _add(session: Session, user: m.User) -> bool:
    """Save a new sign-in. False when someone else saved the same email at the same moment."""
    try:
        with session.begin_nested():
            session.add(user)
    except IntegrityError:
        return False
    return True


def invite(session: Session, *, name: str, email: str, role: str, by: m.User) -> m.User:
    """Give someone a sign-in with one role. An existing sign-in is never changed."""
    if role not in INVITABLE:
        raise AccessRefused("This role cannot be given by invitation.")
    address = email.strip().lower()
    user = session.scalar(select(m.User).where(m.User.email == address))
    if user is not None and user.roles:
        raise AccessRefused("Someone already signs in with this email.")
    if user is None:
        user = m.User(email=address, display_name=name.strip(), roles=[role])
        if not _add(session, user):
            raise AccessRefused("Someone already signs in with this email.")
    elif OWNER not in by.roles:
        raise AccessRefused("Their access was taken away. Only the Owner can give it back.")
    else:  # their access was taken away earlier, and is now given back
        user.display_name, user.roles = name.strip(), [role]
    session.flush()
    _record(session, "team.invite", f"human:{by.email}", user, role=role)
    return user


def remove(session: Session, *, email: str, by: m.User) -> None:
    """Take someone's access away. Their record stays, because past decisions name them."""
    # Every owner is locked first, so two owners cannot remove each other at the same moment.
    users = session.scalars(select(m.User).order_by(m.User.id).with_for_update()).all()
    user = next((u for u in users if u.email == email.strip().lower()), None)
    if user is None or not set(user.roles) & set(INVITABLE):
        raise AccessRefused("This person was not found.")
    if user.id == by.id:
        raise AccessRefused("You cannot remove your own access.")
    removed = [role for role in user.roles if role in INVITABLE]
    user.roles = [role for role in user.roles if role not in INVITABLE]
    _record(session, "team.remove", f"human:{by.email}", user, roles=removed)


def joiner_sign_in(session: Session, person: m.Person, *, by: str | None) -> m.User | None:
    """Find or make the sign-in of someone who was hired. None without an email.

    `by` is the person who asked. A workflow step passes None: the engine audits the step itself,
    and holds the audit log while the step runs.
    """
    if not person.email:
        return None
    address = person.email.strip().lower()
    user = session.scalar(select(m.User).where(m.User.email == address))
    if user is not None:
        # Only a joiner's or an employee's own sign-in: a link must never open a wider role.
        own = user.person_id == person.id and user.roles in ([JOINER], [EMPLOYEE])
        return user if own else None
    user = m.User(email=address, display_name=person.full_name, roles=[JOINER], person_id=person.id)
    session.add(user)
    session.flush()
    if by is not None:
        _record(session, "team.invite", by, user, role=JOINER)
    return user


def become_employee(session: Session, person_id: UUID) -> bool:
    """Turn a new joiner's sign-in into an employee's, once their documents are checked.

    Roles are read on every request, so it works from their next click. Repeating it does nothing.
    The workflow step that calls this is what the audit log records.
    """
    user = session.scalar(select(m.User).where(m.User.person_id == person_id).with_for_update())
    if user is None or JOINER not in user.roles:
        return False
    user.roles = [role for role in user.roles if role not in (JOINER, EMPLOYEE)] + [EMPLOYEE]
    return True


def unlisted_ids(session: Session) -> set[UUID]:
    """People who got a link of their own. The sign-in page, which anyone can see, leaves them out."""
    invited = select(m.AuditEvent.subject_id).where(m.AuditEvent.action == "team.invite")
    hired = select(m.User.id).where(m.User.person_id.in_(select(m.Candidate.person_id)))
    return {UUID(found) for found in session.scalars(invited)} | set(session.scalars(hired))


def join_link(user: m.User, now: datetime, secret: str) -> str:
    """A one-time token that signs this person in."""
    claims = {
        "sub": str(user.id),
        "aud": _AUDIENCE,
        "jti": secrets.token_urlsafe(16),
        "exp": now + LINK_LIFETIME,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def has_joined(session: Session, user: m.User) -> bool:
    """Whether they have opened an invitation."""
    found = select(m.AuditEvent.id).where(
        m.AuditEvent.action == JOINED, m.AuditEvent.subject_id == str(user.id)
    )
    return session.scalar(found.limit(1)) is not None


def use_join_link(session: Session, token: str, now: datetime, secret: str) -> m.User:
    """Check a link and use it up. Every failure gives the same answer, so nothing leaks."""
    refused = InvalidJoinLink("This link is not valid any more. Please ask for a new one.")
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience=_AUDIENCE,
            options={"require": ["exp", "jti", "sub"], "verify_exp": False},
        )
    except jwt.PyJWTError:
        raise refused from None
    if claims["exp"] <= now.timestamp():  # the app's clock, the same one that issued it
        raise refused
    # The row lock makes two uses at once take turns, so only the first finds the link unused.
    user = session.scalar(select(m.User).where(m.User.id == claims["sub"]).with_for_update())
    if user is None or not user.roles:
        raise refused
    used = session.scalars(
        select(m.AuditEvent).where(
            m.AuditEvent.action == JOINED, m.AuditEvent.subject_id == str(user.id)
        )
    )
    if any(event.data.get("link") == claims["jti"] for event in used):
        raise refused
    _record(session, JOINED, f"human:{user.email}", user, link=claims["jti"])
    return user
