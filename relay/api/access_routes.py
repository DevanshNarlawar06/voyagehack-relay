"""The Owner's team, one-time sign-in links, and a new joiner's own page."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from relay.access import service
from relay.access.joiner import Status, Task, onboarding_of
from relay.api import schemas as s
from relay.api import uploads
from relay.api.deps import Auth, Db, Services, issue_token, signing_secret
from relay.api.ratelimit import login_limiter
from relay.db import models as m

router = APIRouter(prefix="/api/v1", tags=["access"])

Email = Annotated[str, Field(max_length=320, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")]


class MemberOut(BaseModel):
    """Someone with access."""

    email: str
    display_name: str
    roles: list[str]
    joined: bool
    you: bool


class TeamOut(BaseModel):
    """The team, and the roles that can be given."""

    members: list[MemberOut]
    roles: list[str]
    can_manage: bool


class InviteIn(BaseModel):
    """Who to invite."""

    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    email: Email
    role: str = Field(max_length=50)


class EmailIn(BaseModel):
    """One person, by email."""

    email: Email


class JoinLinkOut(BaseModel):
    """A one-time token for `/join`. Shown once, never stored."""

    email: str
    token: str


class JoinIn(BaseModel):
    """The token from an invitation."""

    token: str = Field(max_length=2000)


class StageOut(BaseModel):
    """One stage of onboarding, in a joiner's words."""

    label: str
    status: Status


class MyOnboardingOut(BaseModel):
    """A joiner's own onboarding, and the one thing waiting for them."""

    role_title: str | None
    department: str | None
    joining_date: date | None
    stages: list[StageOut]
    todo: Task | None
    employee_code: str | None
    roles: list[str]  # the browser learns here that a joiner became an employee


class TodoLinkOut(BaseModel):
    """Opens the page for what is waiting."""

    todo: Task
    token: str


def _refuse(exc: service.AccessRefused) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("/team")
def list_team(auth: Auth, session: Db) -> TeamOut:
    """Who can sign in to run the company's HR."""
    auth.require("team.read")
    return TeamOut(
        members=[
            MemberOut(
                email=u.email,
                display_name=u.display_name,
                roles=u.roles,
                joined=service.has_joined(session, u),
                you=u.id == auth.user.id,
            )
            for u in service.team(session)
        ],
        roles=service.roles_to_give(auth.user),
        can_manage=service.OWNER in auth.user.roles,
    )


@router.post("/team", status_code=status.HTTP_201_CREATED)
def invite(body: InviteIn, auth: Auth, session: Db, services: Services) -> JoinLinkOut:
    """Invite someone with one role, and get the link to send them."""
    auth.require("team.invite", attributes={"role": body.role})
    try:
        user = service.invite(
            session,
            name=body.name,
            email=body.email,
            role=body.role,
            by=auth.user,
        )
    except service.AccessRefused as exc:
        raise _refuse(exc) from None
    return JoinLinkOut(
        email=user.email,
        token=service.join_link(user, services.clock(), signing_secret(services.config)),
    )


@router.post("/team/links")
def new_link(body: EmailIn, auth: Auth, session: Db, services: Services) -> JoinLinkOut:
    """A fresh link for someone on the team who lost theirs."""
    auth.require("team.link")
    wanted = body.email.strip().lower()
    user = next((u for u in service.team(session) if u.email == wanted), None)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This person was not found.")
    return JoinLinkOut(
        email=user.email,
        token=service.join_link(user, services.clock(), signing_secret(services.config)),
    )


@router.post("/team/removals", status_code=status.HTTP_204_NO_CONTENT)
def remove(body: EmailIn, auth: Auth, session: Db) -> None:
    """Take someone's access away. It stops working at their next click."""
    auth.require("team.remove")
    try:
        service.remove(session, email=body.email, by=auth.user)
    except service.AccessRefused as exc:
        raise _refuse(exc) from None


@router.post("/auth/join", tags=["auth"])
def join(body: JoinIn, request: Request, session: Db, services: Services) -> s.SessionOut:
    """Sign in with a one-time link. The link is the credential, so there is no access code."""
    if not login_limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again soon.")
    try:
        user = service.use_join_link(
            session, body.token, services.clock(), signing_secret(services.config)
        )
    except service.InvalidJoinLink as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    return s.SessionOut(
        token=issue_token(user.email, services.config), user=s.UserOut.model_validate(user)
    )


@router.post("/hires/{candidate_ref}/sign-in-link")
def joiner_link(candidate_ref: str, auth: Auth, session: Db, services: Services) -> JoinLinkOut:
    """HR gets a new joiner's sign-in link, to send to them."""
    auth.require("documents.request")
    person = session.scalar(
        select(m.Person)
        .join(m.Candidate, m.Candidate.person_id == m.Person.id)
        .where(m.Candidate.external_ref == candidate_ref)
    )
    if person is None or onboarding_of(session, person.id) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Their onboarding has not started yet.")
    user = service.joiner_sign_in(session, person, by=f"human:{auth.user.email}")
    if user is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "They have no email, or someone else signs in with it."
        )
    return JoinLinkOut(
        email=user.email,
        token=service.join_link(user, services.clock(), signing_secret(services.config)),
    )


@router.get("/me/onboarding")
def my_onboarding(auth: Auth, session: Db) -> MyOnboardingOut:
    """A new joiner's own progress. It only ever reads the signed-in person's record."""
    auth.require("onboarding.status.read")
    found = onboarding_of(session, auth.user.person_id) if auth.user.person_id else None
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Your onboarding has not started yet.")
    return MyOnboardingOut(
        role_title=found.role_title,
        department=found.department,
        joining_date=found.joining_date,
        stages=[StageOut(label=x.label, status=x.status) for x in found.stages],
        todo=found.todo,
        employee_code=found.employee_code,
        roles=auth.user.roles,
    )


@router.post("/me/onboarding/link", status_code=status.HTTP_201_CREATED)
def my_link(auth: Auth, session: Db, services: Services) -> TodoLinkOut:
    """Open what is waiting: the document upload or the company policies."""
    auth.require("onboarding.status.read")
    person_id = auth.user.person_id
    found = onboarding_of(session, person_id) if person_id else None
    if person_id is None or found is None or found.todo is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is nothing for you to do right now.")
    return TodoLinkOut(
        todo=found.todo,
        token=uploads.issue_link(session, person_id, found.run_id, services.clock()),
    )
