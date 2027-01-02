"""Workflows as HR sees them: read, draft, check, make live, go back (PRD 11.1, 16.1).

A draft holds structured changes and is built into a definition by `relay.workflows.editor`, so
nobody sends YAML. Runs already in flight keep the version they started with.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from relay.api.deps import ApiServices, Auth, Db, Services
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.dsl.model import Step, WorkflowDefinition, parse_definition
from relay.core.registry.store import PERSON_PREFIX, DefinitionStore, InvalidDefinition
from relay.core.registry.validate import validate_definition
from relay.db import models as m
from relay.workflows import catalogue as words
from relay.workflows import editor

router = APIRouter(prefix="/api/v1", tags=["workflows"])

# A wait step is Tempo at work; a parked or paused step is not an agent working.
_WORKING = (
    m.StepStatus.READY,
    m.StepStatus.RUNNING,
    m.StepStatus.WAITING_TIMER,
    m.StepStatus.RETRY_SCHEDULED,
)
_OPEN_RUNS = (m.RunStatus.RUNNING, m.RunStatus.WAITING)

READ, EDIT, ACTIVATE = "workflow.read", "workflow.edit", "workflow.activate"


class StepOut(BaseModel):
    """One step in plain words. `agent` is empty when a person has it, and `role` says who.

    `used_by` names the later steps that have to go first before this one can be taken out.
    """

    id: str
    title: str
    does: str
    agent: str | None
    role: str | None
    needs: list[str]
    sees: list[str]
    not_shown: list[str]
    passes_on: list[str]
    remind_after_hours: list[int]
    escalate_after_hours: int | None
    can_remind: bool
    can_remove: bool
    locked_because: str | None
    used_by: list[str]
    added_by_hr: bool


class ActivityOut(BaseModel):
    """What one agent is doing. `last` is the title of the step it finished most recently."""

    agent: str
    working: int
    done: int
    last: str | None = None
    last_at: datetime | None = None


class VersionOut(BaseModel):
    """One stored version."""

    version: int
    label: str
    live: bool
    activated_by: str | None
    activated_at: datetime | None


class WorkflowRowOut(BaseModel):
    """A workflow in the list."""

    name: str
    label: str
    description: str | None
    version: int
    version_label: str
    editable: bool
    why_locked: str | None
    has_draft: bool
    steps: int
    people_steps: int


class DraftOut(BaseModel):
    """Changes that are not live, with what they would do."""

    changes: editor.Changes
    base_version: int
    updated_by: str
    summary: list[str]
    problems: list[str]


class WorkflowOut(WorkflowRowOut):
    """A workflow with its steps, draft and versions."""

    step_list: list[StepOut]
    message_to: str | None
    draft: DraftOut | None
    versions: list[VersionOut]


class CheckOut(BaseModel):
    """What the draft would change, and what stops it going live."""

    ready: bool
    summary: list[str]
    problems: list[str]


class RollbackIn(BaseModel):
    """The version to make live again."""

    version: int


def _version_label(version: int) -> str:
    first = editor.FIRST_CUSTOM_VERSION
    return f"Your version {version - first + 1}" if version >= first else f"Built-in {version}"


def _live(session: Session, name: str) -> WorkflowDefinition:
    try:
        return DefinitionStore().active(session, name)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This workflow was not found.") from None


def _draft(session: Session, name: str) -> m.WorkflowDraft | None:
    return session.scalar(select(m.WorkflowDraft).where(m.WorkflowDraft.workflow == name))


def _step_out(wf: WorkflowDefinition, step: Step, known: list[str]) -> StepOut:
    info = words.workflow_info(wf.name)
    text = words.step_info(wf.name, step)
    sees = words.given(step)
    remind, tell = editor.reminders(step)
    locked = editor.lock_reason(step, info, wf) if info.editable else info.why_locked

    def label(fact: str) -> str:
        return info.labels.get(fact, words.humanize(fact))

    return StepOut(
        id=step.id,
        title=text.title,
        does=text.does,
        agent=words.agent_of(wf.name, step),
        role=step.task.assignee_role if step.task else None,
        needs=step.needs,
        sees=[label(f) for f in sees],
        not_shown=[label(f) for f in known if f not in sees],
        passes_on=[label(f) for f in step.outputs],
        remind_after_hours=remind,
        escalate_after_hours=tell,
        can_remind=info.editable and editor.can_remind(step),
        can_remove=locked is None,
        locked_because=locked,
        used_by=list(dict.fromkeys(s.id for s, _ in editor.used_by(wf, step.id))),
        added_by_hr=step.id.startswith(words.ADDED_PREFIX),
    )


def _steps_out(wf: WorkflowDefinition) -> list[StepOut]:
    known = [f for f in wf.context if f != "consented_purposes"]
    out = []
    for step in wf.flat_steps():
        out.append(_step_out(wf, step, known))
        known += [f for f in step.outputs if f not in known and f != "consented_purposes"]
    return out


def _row_out(wf: WorkflowDefinition, has_draft: bool) -> WorkflowRowOut:
    info = words.workflow_info(wf.name)
    steps = wf.flat_steps()
    return WorkflowRowOut(
        name=wf.name,
        label=info.label,
        description=wf.description,
        version=wf.version,
        version_label=_version_label(wf.version),
        editable=info.editable,
        why_locked=info.why_locked,
        has_draft=has_draft,
        steps=len(steps),
        people_steps=sum(s.kind == "human" for s in steps),
    )


def _build(
    session: Session, services: ApiServices, live: WorkflowDefinition, draft: m.WorkflowDraft
) -> WorkflowDefinition:
    """The draft as a new version, or ChangeRefused with every problem."""
    if draft.base_version != live.version:
        raise editor.ChangeRefused(
            ["Someone made another version live after this draft was started. Please start again."]
        )
    changes = editor.Changes.model_validate(draft.changes)
    if not editor.summarize(live, changes, words.workflow_info(live.name)):
        raise editor.ChangeRefused(["Nothing has changed yet."])
    latest = session.scalar(
        select(func.max(m.WorkflowDefinition.version)).where(m.WorkflowDefinition.name == live.name)
    )
    version = max(editor.FIRST_CUSTOM_VERSION - 1, latest or 0) + 1
    built = editor.apply_changes(live, changes, words.workflow_info(live.name), version)
    problems = validate_definition(built, services.policy.policies(session))
    if problems:
        raise editor.ChangeRefused(problems)
    return built


def _check(
    session: Session, services: ApiServices, live: WorkflowDefinition, draft: m.WorkflowDraft
) -> CheckOut:
    changes = editor.Changes.model_validate(draft.changes)
    summary = editor.summarize(live, changes, words.workflow_info(live.name))
    try:
        _build(session, services, live, draft)
    except editor.ChangeRefused as exc:
        return CheckOut(ready=False, summary=summary, problems=exc.problems)
    return CheckOut(ready=True, summary=summary, problems=[])


def _audit(session: Session, auth: Auth, action: str, name: str, data: dict[str, object]) -> None:
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"{PERSON_PREFIX}{auth.user.email}",
            action=action,
            subject_type="workflow",
            subject_id=name,
            data=data,
        ),
    )


@router.get("/agents")
def list_agents(auth: Auth) -> list[words.AgentInfo]:
    """The five agents, in plain words."""
    auth.require(READ)
    return list(words.load_agents())


@router.get("/agents/activity")
def list_agent_activity(auth: Auth, session: Db, services: Services) -> list[ActivityOut]:
    """What each agent is doing now and finished in the last 7 days, counted from real steps."""
    auth.require(READ)
    found = {a.id: ActivityOut(agent=a.id, working=0, done=0) for a in words.load_agents()}
    since = services.clock() - timedelta(days=7)
    rows = session.execute(
        select(
            m.WorkflowRun.definition_name,
            m.WorkflowRun.definition_version,
            m.StepRun.step_id,
            m.StepRun.status,
            func.count(),
            func.max(m.StepRun.finished_at),
        )
        .join(m.WorkflowRun, m.WorkflowRun.id == m.StepRun.run_id)
        .where(
            or_(
                m.StepRun.status.in_(_WORKING) & m.WorkflowRun.status.in_(_OPEN_RUNS),
                (m.StepRun.status == m.StepStatus.SUCCEEDED) & (m.StepRun.finished_at >= since),
            )
        )
        .group_by(
            m.WorkflowRun.definition_name,
            m.WorkflowRun.definition_version,
            m.StepRun.step_id,
            m.StepRun.status,
        )
    ).all()
    store, steps = DefinitionStore(), dict[tuple[str, int], dict[str, Step]]()
    for name, version, step_id, state, count, finished in rows:
        if (name, version) not in steps:
            flat = store.get(session, name, version).flat_steps()
            steps[name, version] = {s.id: s for s in flat}
        step = steps[name, version][step_id]
        if (agent := words.agent_of(name, step)) is None:
            continue
        out = found[agent]
        if state is not m.StepStatus.SUCCEEDED:
            out.working += count
        else:
            out.done += count
            if finished and (out.last_at is None or finished > out.last_at):
                out.last_at, out.last = finished, words.step_info(name, step).title
    return list(found.values())


@router.get("/workflows")
def list_workflows(auth: Auth, session: Db) -> list[WorkflowRowOut]:
    """Every live workflow."""
    auth.require(READ)
    drafts = set(session.scalars(select(m.WorkflowDraft.workflow)))
    rows = session.scalars(
        select(m.WorkflowDefinition)
        .where(m.WorkflowDefinition.status == m.DefinitionStatus.ACTIVE)
        .order_by(m.WorkflowDefinition.name)
    )
    return [_row_out(parse_definition(row.yaml), row.name in drafts) for row in rows]


@router.get("/workflows/{name}")
def get_workflow(name: str, auth: Auth, session: Db, services: Services) -> WorkflowOut:
    """A workflow's steps in plain words, its draft and its versions."""
    auth.require(READ)
    live = _live(session, name)
    draft = _draft(session, name)
    info = words.workflow_info(name)
    versions = session.scalars(
        select(m.WorkflowDefinition)
        .where(m.WorkflowDefinition.name == name)
        .order_by(m.WorkflowDefinition.version.desc())
    )
    checked = _check(session, services, live, draft) if draft else None
    return WorkflowOut(
        **_row_out(live, draft is not None).model_dump(),
        step_list=_steps_out(live),
        message_to=info.message_to.who if info.message_to else None,
        draft=DraftOut(
            changes=editor.Changes.model_validate(draft.changes),
            base_version=draft.base_version,
            updated_by=draft.updated_by,
            summary=checked.summary,
            problems=checked.problems,
        )
        if draft and checked
        else None,
        versions=[_version_out(row) for row in versions],
    )


@router.put("/workflows/{name}/draft")
def save_workflow_draft(
    name: str, body: editor.Changes, auth: Auth, session: Db, services: Services
) -> CheckOut:
    """Save changes and say what they would do. Nothing runs differently until they go live."""
    auth.require(EDIT)
    live = _live(session, name)
    info = words.workflow_info(name)
    if not info.editable:
        raise HTTPException(status.HTTP_409_CONFLICT, info.why_locked)
    draft = _draft(session, name)
    if draft is None:
        draft = m.WorkflowDraft(workflow=name)
        session.add(draft)
    draft.base_version = live.version
    draft.changes = body.model_dump(mode="json", exclude_none=True)
    draft.updated_by = auth.user.email
    session.flush()
    checked = _check(session, services, live, draft)
    session.commit()
    return checked


@router.delete("/workflows/{name}/draft", status_code=status.HTTP_204_NO_CONTENT)
def discard_workflow_draft(name: str, auth: Auth, session: Db) -> None:
    """Throw the changes away. The live version is not touched."""
    auth.require(EDIT)
    draft = _draft(session, name)
    if draft is not None:
        session.delete(draft)
        session.commit()


@router.post("/workflows/{name}/check")
def check_workflow_draft(name: str, auth: Auth, session: Db, services: Services) -> CheckOut:
    """Check the saved draft against the live version and today's policies."""
    auth.require(EDIT)
    live = _live(session, name)
    draft = _draft(session, name)
    if draft is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "There are no saved changes.")
    return _check(session, services, live, draft)


@router.post("/workflows/{name}/activate")
def activate_workflow(name: str, auth: Auth, session: Db, services: Services) -> VersionOut:
    """Make the draft live for new runs. It is checked again here, so a bad draft cannot pass."""
    auth.require(ACTIVATE)
    draft = session.scalar(
        select(m.WorkflowDraft).where(m.WorkflowDraft.workflow == name).with_for_update()
    )
    live = _live(session, name)
    if draft is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "There are no saved changes.")
    actor = f"{PERSON_PREFIX}{auth.user.email}"
    try:
        built = _build(session, services, live, draft)
        row = DefinitionStore().register(
            session,
            editor.to_yaml(built),
            policies=services.policy.policies(session),
            deps=None,
            actor=actor,
        )
    except (editor.ChangeRefused, InvalidDefinition) as exc:
        problems = exc.problems if isinstance(exc, editor.ChangeRefused) else exc.errors
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems)) from None
    changes = editor.Changes.model_validate(draft.changes)
    _audit(
        session,
        auth,
        "workflow.activated",
        name,
        {
            "from_version": live.version,
            "version": built.version,
            "drafted_by": draft.updated_by,
            "changes": editor.summarize(live, changes, words.workflow_info(name)),
        },
    )
    session.delete(draft)
    session.commit()
    return _version_out(row)


@router.post("/workflows/{name}/rollback")
def rollback_workflow(
    name: str, body: RollbackIn, auth: Auth, session: Db, services: Services
) -> VersionOut:
    """Make an earlier version live again. Later versions stay stored."""
    auth.require(ACTIVATE)
    live = _live(session, name)
    try:
        row = DefinitionStore().activate(
            session,
            name,
            body.version,
            policies=services.policy.policies(session),
            deps=None,
            actor=f"{PERSON_PREFIX}{auth.user.email}",
        )
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That version was not found.") from None
    except InvalidDefinition as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That version no longer fits today's rules."
        ) from exc
    _audit(
        session,
        auth,
        "workflow.rolled_back",
        name,
        {"from_version": live.version, "version": body.version},
    )
    session.commit()
    return _version_out(row)


def _version_out(row: m.WorkflowDefinition) -> VersionOut:
    return VersionOut(
        version=row.version,
        label=_version_label(row.version),
        live=row.status is m.DefinitionStatus.ACTIVE,
        activated_by=(row.activated_by or "").removeprefix(PERSON_PREFIX) or None,
        activated_at=row.activated_at,
    )
