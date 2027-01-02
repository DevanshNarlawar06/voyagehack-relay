"""The `/api/v1` routes (PRD 16.1). Each one authorizes, delegates, and shapes the response."""

from __future__ import annotations

import asyncio
import hmac
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import yaml
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api import schemas as s
from relay.api import task_decisions as td
from relay.api import views
from relay.api.deps import Auth, CurrentUser, Db, EngineGateway, Services, issue_token
from relay.api.ratelimit import login_limiter
from relay.config import get_settings
from relay.connectors.base import FaultControl, HealthStatus
from relay.core.audit.verifier import VerifyResult, verify_chain
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.cost.metrics import MetricsSummary, compute_metrics
from relay.core.engine.engine import EventReused, TriggerRefused
from relay.core.errors import TransientError
from relay.core.policy import PolicyTestFailure, SubjectRef
from relay.core.policy.packs import PACK_NAMES, PolicySet, parse_pack
from relay.db import models as m

router = APIRouter(prefix="/api/v1")


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} was not found.")


def _require_engine(engine: EngineGateway | None) -> EngineGateway:
    if engine is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The workflow engine is not running."
        )
    return engine


# ---------------------------------------------------------------- auth


@router.get("/auth/demo-users", tags=["auth"])
def demo_users(session: Db, services: Services) -> list[s.UserOut]:
    """List seeded users for the sign-in screen. Demo mode only (PRD 3.2: no production SSO)."""
    if not services.config.app.demo_mode:
        raise _not_found("This page")
    users = session.scalars(select(m.User).order_by(m.User.display_name))
    return [s.UserOut.model_validate(user) for user in users]


@router.post("/auth/demo-login", tags=["auth"])
def demo_login(body: s.LoginIn, request: Request, session: Db, services: Services) -> s.SessionOut:
    """Sign in as a seeded user. Demo mode only, with no password by design.

    A public deployment sets `RELAY_ACCESS_CODE`, and then every sign-in must carry it.
    """
    if not services.config.app.demo_mode:
        raise _not_found("This page")
    if not login_limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again soon.")
    code = get_settings().relay_access_code
    if code and not hmac.compare_digest(body.access_code.encode(), code.encode()):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Enter the access code you were given for this demo."
        )
    user = session.scalar(select(m.User).where(m.User.email == body.email))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown demo user.")
    return s.SessionOut(
        token=issue_token(user.email, services.config), user=s.UserOut.model_validate(user)
    )


@router.get("/auth/me", tags=["auth"])
def me(user: CurrentUser) -> s.UserOut:
    """Return the signed-in person."""
    return s.UserOut.model_validate(user)


# ---------------------------------------------------------------- events and runs


@router.post("/events", status_code=status.HTTP_202_ACCEPTED, tags=["runs"])
def post_event(body: s.EventIn, auth: Auth, session: Db, services: Services) -> s.EventOut:
    """Ingest a domain event, which starts the matching workflows."""
    auth.require("events.ingest")
    engine = _require_engine(services.engine)
    session.commit()  # the engine works in its own transaction
    try:
        result = engine.receive_event(
            body.event,
            body.payload,
            actor=f"human:{auth.user.email}",
            subject_id=body.subject_id,
            event_id=body.event_id,
        )
    except TriggerRefused as exc:
        # Already audited as a DENY. PRD 5.1: no recorded approval, no onboarding.
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except EventReused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    return s.EventOut(run_ids=result.run_ids, existing=result.existing)


def _run_scope(auth: Auth) -> set[str] | None:
    """Return None for all runs, or a manager's team, or refuse (PRD 16.1: own team)."""
    if auth.check("runs.read").effect == "ALLOW":
        return None
    auth.require("runs.read.team")
    return views.team_subject_ids(auth.session, auth.user)


@router.get("/runs", tags=["runs"])
def list_runs(
    auth: Auth,
    session: Db,
    run_status: Annotated[m.RunStatus | None, Query(alias="status")] = None,
    workflow: Annotated[str | None, Query(max_length=100)] = None,
) -> list[s.RunOut]:
    """List runs, newest first, optionally for one workflow. Managers see their own team."""
    scope = _run_scope(auth)
    return views.list_runs(
        session,
        status=run_status.value if run_status else None,
        subject_ids=scope,
        workflow=workflow,
    )


def _get_run(session: Session, run_id: UUID) -> m.WorkflowRun:
    run = session.get(m.WorkflowRun, run_id)
    if run is None:
        raise _not_found("This run")
    return run


@router.get("/runs/{run_id}", tags=["runs"])
def get_run(run_id: UUID, auth: Auth, session: Db) -> s.RunDetailOut:
    """Return a run with its graph, decisions, costs and timeline."""
    scope = _run_scope(auth)
    run = _get_run(session, run_id)
    if scope is not None and not views.about_one_of(run, scope):
        raise _not_found("This run")
    return views.run_detail(session, run)


@router.post("/runs/{run_id}/cancel", status_code=status.HTTP_204_NO_CONTENT, tags=["runs"])
def cancel_run(
    run_id: UUID, auth: Auth, session: Db, services: Services, body: s.CancelIn | None = None
) -> None:
    """Cancel a run."""
    auth.require("runs.cancel")
    engine = _require_engine(services.engine)
    _get_run(session, run_id)
    session.commit()  # the engine works in its own transaction
    reason = body.reason if body else s.CancelIn().reason
    engine.cancel_run(run_id, actor=f"human:{auth.user.email}", reason=reason)


# ---------------------------------------------------------------- human tasks


@router.get("/tasks", tags=["tasks"])
def list_tasks(auth: Auth, session: Db) -> list[s.TaskOut]:
    """Return the open tasks for the signed-in person's roles."""
    auth.require("tasks.read")
    return views.list_tasks(session, auth.user)


def _task_error(exc: Exception) -> HTTPException:
    if isinstance(exc, td.TaskNotFound):
        return _not_found("This task")
    if isinstance(exc, td.TaskRefused):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, td.TaskConflict):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, td.EngineUnavailable):
        return HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The workflow engine is not running."
        )
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


_TASK_ERRORS = (
    td.TaskNotFound,
    td.TaskRefused,
    td.TaskConflict,
    td.InvalidDecision,
    td.EngineUnavailable,
)


def _task_response(session: Session, task: m.HumanTask, user: m.User) -> s.TaskOut:
    step_id = session.scalar(select(m.StepRun.step_id).where(m.StepRun.id == task.step_run_id))
    return views.task_out(session, task, step_id, user=user)


@router.get("/tasks/{task_id}/result", tags=["tasks"])
def task_result(task_id: UUID, auth: Auth, session: Db) -> s.NextStepOut:
    """What Relay has done since a task was decided, and who has the work now."""
    auth.require("tasks.read")
    task = session.get(m.HumanTask, task_id)
    if task is None or task.assignee_role not in auth.user.roles:
        raise _not_found("This task")
    return views.next_step(session, task)


@router.post("/tasks/{task_id}/reveal", tags=["tasks"])
def reveal_task(task_id: UUID, auth: Auth, session: Db, response: Response) -> dict[str, str]:
    """Show the encrypted details on an open task to the person deciding it. Every look is audited."""
    auth.require("tasks.reveal")
    try:
        facts = td.reveal(session, task_id, auth.user)
    except _TASK_ERRORS as exc:
        raise _task_error(exc) from None
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return facts


@router.post("/tasks/{task_id}/claim", tags=["tasks"])
def claim_task(task_id: UUID, auth: Auth, session: Db) -> s.TaskOut:
    """Take a task from the role's queue."""
    auth.require("tasks.claim")
    try:
        task = td.claim_task(session, task_id, auth.user)
    except _TASK_ERRORS as exc:
        raise _task_error(exc) from None
    session.commit()
    return _task_response(session, task, auth.user)


@router.post("/tasks/{task_id}/decide", tags=["tasks"])
def decide_task(
    task_id: UUID, body: s.DecideIn, auth: Auth, session: Db, services: Services
) -> s.TaskOut:
    """Record a decision. Reserved decisions need a human holding the routed role (PRD 6.3)."""
    try:
        task = td.decide_task(auth, services.engine, task_id, body.option, body.reason, body.output)
    except _TASK_ERRORS as exc:
        raise _task_error(exc) from None
    session.commit()
    return _task_response(session, task, auth.user)


# ---------------------------------------------------------------- policies


def _check_pack(pack: str) -> str:
    if pack not in PACK_NAMES:
        raise _not_found("This policy pack")
    return pack


def _draft(session: Session, pack: str) -> m.PolicyDraft | None:
    return session.scalar(select(m.PolicyDraft).where(m.PolicyDraft.pack == pack))


def _latest_activations(session: Session) -> dict[str, m.PolicyVersion]:
    """The most recent activation of each pack, in one query."""
    rows = session.scalars(
        select(m.PolicyVersion)
        .distinct(m.PolicyVersion.pack)
        .where(m.PolicyVersion.activated_at.is_not(None))
        .order_by(m.PolicyVersion.pack, m.PolicyVersion.activated_at.desc())
    )
    return {row.pack: row for row in rows}


def _summary(policies: PolicySet, latest: m.PolicyVersion | None, pack: str) -> s.PolicySummaryOut:
    active = getattr(policies, pack)
    return s.PolicySummaryOut(
        pack=pack,
        version=active.version,
        owner=active.owner,
        activated_by=latest.activated_by if latest else "bootstrap",
        activated_at=latest.activated_at if latest else None,
    )


@router.get("/policies", tags=["policies"])
def list_policies(auth: Auth, session: Db, services: Services) -> list[s.PolicySummaryOut]:
    """List policy packs and their active versions."""
    auth.require("policy.read")
    policies = services.policy.policies(session)
    latest = _latest_activations(session)
    return [_summary(policies, latest.get(pack), pack) for pack in PACK_NAMES]


@router.get("/policies/{pack}", tags=["policies"])
def get_policy(pack: str, auth: Auth, session: Db, services: Services) -> s.PolicyOut:
    """Return a pack's active source, its draft and its version history."""
    auth.require("policy.read")
    _check_pack(pack)
    latest = _latest_activations(session).get(pack)
    summary = _summary(services.policy.policies(session), latest, pack)
    content = latest.content if latest else services.policy.bootstrap_source(pack)
    draft = _draft(session, pack)
    history = sorted(
        services.policy.history(session, pack), key=lambda row: row.version, reverse=True
    )
    return s.PolicyOut(
        **summary.model_dump(),
        content=content,
        draft=draft.content if draft else None,
        draft_tests=draft.tests if draft else None,
        history=[
            s.PolicyHistoryOut(
                version=row.version, activated_by=row.activated_by, activated_at=row.activated_at
            )
            for row in history
        ],
    )


@router.put("/policies/{pack}/draft", status_code=status.HTTP_204_NO_CONTENT, tags=["policies"])
def save_draft(pack: str, body: s.DraftIn, auth: Auth, session: Db) -> None:
    """Save an edited pack. Nothing changes until it passes its tests and is activated."""
    auth.require("policy.edit")
    _check_pack(pack)
    draft = _draft(session, pack)
    if draft is None:
        draft = m.PolicyDraft(
            pack=pack, content=body.content, tests=body.tests, updated_by=auth.user.email
        )
        session.add(draft)
    else:
        draft.content = body.content
        draft.tests = body.tests
        draft.updated_by = auth.user.email
    session.commit()


def _require_draft(session: Session, pack: str) -> m.PolicyDraft:
    draft = _draft(session, pack)
    if draft is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save a draft of this pack first.")
    return draft


@router.post("/policies/{pack}/test", tags=["policies"])
def test_policy(pack: str, auth: Auth, session: Db, services: Services) -> list[s.TestResultOut]:
    """Run every policy test case against the draft."""
    auth.require("policy.edit")
    _check_pack(pack)
    draft = _require_draft(session, pack)
    try:
        results = services.policy.test(session, parse_pack(draft.content), draft.tests)
    except (ValueError, ValidationError, yaml.YAMLError) as exc:
        return [s.TestResultOut(name="the draft is valid", passed=False, detail=_first_line(exc))]
    return [
        s.TestResultOut(name=f"{r.pack}: {r.name}", passed=r.passed, detail=r.detail or None)
        for r in results
    ]


def _first_line(exc: Exception) -> str:
    return str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__


@router.post("/policies/{pack}/activate", tags=["policies"])
def activate_policy(pack: str, auth: Auth, session: Db, services: Services) -> s.PolicySummaryOut:
    """Activate the draft. The tests run again here, so a failing draft can never go live."""
    auth.require("policy.activate")
    _check_pack(pack)
    draft = _require_draft(session, pack)
    try:
        if parse_pack(draft.content).pack != pack:
            raise ValueError(f"This draft is not the {pack} pack.")
        services.policy.activate(
            session, draft.content, actor=auth.user.email, draft_tests=draft.tests
        )
    except PolicyTestFailure as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Policy tests failed; it was not activated."
        ) from exc
    except (ValueError, ValidationError, yaml.YAMLError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _first_line(exc)) from None
    session.delete(draft)
    session.commit()
    return _summary(services.policy.policies(session), _latest_activations(session).get(pack), pack)


@router.post("/policies/{pack}/rollback", tags=["policies"])
def rollback_policy(
    pack: str, body: s.RollbackIn, auth: Auth, session: Db, services: Services
) -> s.PolicySummaryOut:
    """Make an earlier version active again. Its tests run first."""
    auth.require("policy.activate")
    _check_pack(pack)
    try:
        services.policy.rollback(session, pack, body.version, actor=auth.user.email)
    except PolicyTestFailure as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That version fails the current tests."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _first_line(exc)) from None
    session.commit()
    return _summary(services.policy.policies(session), _latest_activations(session).get(pack), pack)


# ---------------------------------------------------------------- kill switches and controls


@router.get("/kill-switches", tags=["controls"])
def list_kill_switches(auth: Auth, session: Db) -> list[s.KillSwitchOut]:
    """List kill switches, latest change first."""
    auth.require("kill_switch.read")
    rows = session.scalars(select(m.KillSwitch).order_by(m.KillSwitch.set_at.desc()))
    return [_kill_out(row) for row in rows]


def _kill_out(row: m.KillSwitch) -> s.KillSwitchOut:
    return s.KillSwitchOut(
        scope=row.scope.value,
        target=row.target,
        active=row.active,
        set_by=row.set_by,
        set_at=row.set_at,
        note=row.note,
    )


@router.post("/kill-switches", tags=["controls"])
def set_kill_switch(
    body: s.KillSwitchIn, auth: Auth, session: Db, services: Services
) -> s.KillSwitchOut:
    """Set or release a kill switch."""
    auth.require("kill_switch.set")
    row = services.policy.set_kill_switch(
        session, body.scope, body.target, active=body.active, actor=auth.user.email, note=body.note
    )
    session.commit()
    return _kill_out(row)


@router.get("/connectors/health", tags=["controls"])
async def connector_health(auth: Auth, services: Services) -> list[HealthStatus]:
    """Check every connector's system."""
    await asyncio.to_thread(auth.require, "connectors.read")
    return list(await asyncio.gather(*(c.health() for c in services.connectors.values())))


def _fault_control(services: Services) -> FaultControl:
    if not services.config.app.demo_mode or services.faults is None:
        raise _not_found("This page")
    return services.faults


@router.get("/controls/faults", tags=["controls"])
async def list_faults(auth: Auth, services: Services) -> list[dict[str, object]]:
    """List injected faults. Demo mode only."""
    await asyncio.to_thread(auth.require, "connectors.read")
    control = _fault_control(services)
    try:
        return await control.list()
    except TransientError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, exc.reason) from None


@router.post("/controls/faults", status_code=status.HTTP_201_CREATED, tags=["controls"])
async def add_fault(body: s.FaultIn, auth: Auth, services: Services) -> dict[str, object]:
    """Inject a fault into a mock system. Demo mode only."""
    await asyncio.to_thread(auth.require, "controls.fault")
    control = _fault_control(services)
    try:
        return await control.add(body.system, body.fault)
    except TransientError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, exc.reason) from None


@router.delete("/controls/faults", status_code=status.HTTP_204_NO_CONTENT, tags=["controls"])
async def clear_faults(auth: Auth, services: Services) -> None:
    """Remove every injected fault. Demo mode only."""
    await asyncio.to_thread(auth.require, "controls.fault")
    control = _fault_control(services)
    try:
        await control.clear()
    except TransientError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, exc.reason) from None


# ---------------------------------------------------------------- audit


@router.get("/audit", tags=["audit"])
def list_audit(
    auth: Auth,
    session: Db,
    actor: str | None = None,
    action: str | None = None,
    run_id: UUID | None = None,
    effect: str | None = None,
    before_seq: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[s.AuditEventOut]:
    """Search the audit log, newest first. Page with `before_seq`."""
    auth.require("audit.read")
    query = select(m.AuditEvent).order_by(m.AuditEvent.seq.desc()).limit(limit)
    if actor:
        query = query.where(m.AuditEvent.actor_id == actor)
    if action:
        query = query.where(m.AuditEvent.action.contains(action, autoescape=True))
    if run_id:
        query = query.where(m.AuditEvent.run_id == run_id)
    if effect:
        query = query.where(m.AuditEvent.effect == effect)
    if before_seq is not None:
        query = query.where(m.AuditEvent.seq < before_seq)
    return [s.AuditEventOut.model_validate(event) for event in session.scalars(query)]


@router.get("/audit/verify", tags=["audit"])
def verify_audit(auth: Auth, session: Db) -> VerifyResult:
    """Recompute the hash chain."""
    auth.require("audit.read")
    return verify_chain(session)


@router.get("/audit/{event_id}", tags=["audit"])
def get_audit_event(event_id: UUID, auth: Auth, session: Db) -> s.AuditEventDetailOut:
    """Return one event, with the exact masked payload that left the system, if any."""
    auth.require("audit.read")
    event = session.get(m.AuditEvent, event_id)
    if event is None:
        raise _not_found("This event")
    payload = views.sent_payload(session, event)
    return s.AuditEventDetailOut(
        **s.AuditEventOut.model_validate(event).model_dump(),
        payload=s.ModelPayloadOut.model_validate(payload) if payload else None,
    )


# ---------------------------------------------------------------- metrics and registry


@router.get("/metrics/summary", tags=["metrics"])
def metrics_summary(
    auth: Auth,
    session: Db,
    services: Services,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    workflow: str | None = None,
) -> MetricsSummary:
    """Return the canonical metrics (PRD 3.3)."""
    auth.require("metrics.read")
    config = services.config
    return compute_metrics(
        session, config.infra_costs, config.volumes, start=start, end=end, workflow=workflow
    )


@router.get("/definitions", tags=["registry"])
def list_definitions(auth: Auth, session: Db) -> list[s.DefinitionOut]:
    """List workflow definitions and versions."""
    auth.require("definitions.read")
    rows = session.scalars(
        select(m.WorkflowDefinition).order_by(
            m.WorkflowDefinition.name, m.WorkflowDefinition.version.desc()
        )
    )
    return [s.DefinitionOut.model_validate(row) for row in rows]


# ---------------------------------------------------------------- employees


@router.get("/employees", tags=["employees"])
def list_employees(auth: Auth, session: Db) -> list[s.EmployeeOut]:
    """List employees."""
    auth.require("employee.read")
    return views.list_employees(session)


@router.get("/employees/{employee_id}", tags=["employees"])
def get_employee(employee_id: UUID, auth: Auth, session: Db) -> s.EmployeeDetailOut:
    """Return an employee's record: lifecycle, documents (redacted), consents, data requests."""
    auth.require("employee.read", subject=SubjectRef(type="employee", id=str(employee_id)))
    record = views.employee_detail(session, employee_id)
    if record is None:
        raise _not_found("This employee")
    return record


# ---------------------------------------------------------------- DPDP


@router.get("/data-requests", tags=["dpdp"])
def list_data_requests(auth: Auth, session: Db) -> list[s.DataRequestRowOut]:
    """HR sees every DPDP request; anyone else sees only their own."""
    if auth.check("employee.read").effect == "ALLOW":
        return views.list_data_requests(session, None)
    if auth.user.person_id is None:
        return []
    return views.list_data_requests(session, auth.user.person_id)


@router.get("/data-requests/{request_id}/export", tags=["dpdp"])
def open_data_request_export(
    request_id: UUID, auth: Auth, session: Db, response: Response
) -> dict[str, Any]:
    """Open a prepared copy of someone's data: the person themself, or HR Admin. Always audited."""
    asked = session.get(m.DataRequest, request_id)
    own = asked is not None and asked.person_id == auth.user.person_id
    # Whoever may ask for their own data may read the answer. Anyone else needs HR Admin's right.
    auth.require("data_request.create" if own else "data_request.export.open")
    found = views.data_request_export(session, request_id)
    if found is None:
        raise _not_found("An export for this request")
    person_id, package = found
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action="data_request.export.open",
            subject_type="person",
            subject_id=str(person_id),
            data={"data_request_id": str(request_id), "own": own},
        ),
    )
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return package


@router.post("/data-requests", status_code=status.HTTP_201_CREATED, tags=["dpdp"])
def create_data_request(
    body: s.DataRequestIn, auth: Auth, session: Db, services: Services
) -> s.DataRequestOut:
    """Raise a DPDP request about the signed-in person's own data and start its workflow."""
    auth.require("data_request.create")
    if auth.user.person_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This account is not linked to a person record."
        )
    row = m.DataRequest(
        person_id=auth.user.person_id,
        type=m.DataRequestType(body.type),
        details=body.details,
        field=body.field,
        new_value=body.new_value,
    )
    session.add(row)
    session.flush()
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action=f"data_request.create:{body.type}",
            subject_type="person",
            subject_id=str(auth.user.person_id),
            data={"data_request_id": str(row.id)},
        ),
    )
    session.commit()
    if services.engine is not None:  # no engine (a read-only API) leaves the request queued
        run_ids = services.engine.handle_event(
            "data_request.created",
            {"data_request_id": str(row.id), "type": body.type},
            actor=f"human:{auth.user.email}",
            subject_id=str(auth.user.person_id),
        )
        if run_ids:
            row.run_id = run_ids[0]
            session.commit()
    return s.DataRequestOut(id=row.id, type=row.type.value, status=row.status, run_id=row.run_id)


@router.get("/health", tags=["controls"])
def health(session: Db) -> dict[str, str]:
    """Liveness and database check for Compose. Public, and reveals nothing."""
    session.execute(select(1))
    return {"status": "ok"}
