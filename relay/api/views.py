"""Read models: turn runtime tables into what the console shows. No HTTP in here."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any
from uuid import UUID

import yaml
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased, object_session

from relay.api.schemas import (
    ConsentOut,
    DataRequestRowOut,
    DocumentOut,
    EmployeeDetailOut,
    EmployeeOut,
    EmployeeRequestOut,
    LifecycleOut,
    NextStepOut,
    RunDetailOut,
    RunLinkOut,
    RunOut,
    StepDecisionOut,
    StepOut,
    TaskOut,
    TimelineEventOut,
)
from relay.api.task_packet import describe
from relay.config import get_config
from relay.core.audit.writer import last_sent_payload, recorded_version
from relay.core.dsl.model import parse_definition, parse_duration
from relay.core.engine.sealed import unseal
from relay.core.policy import PolicyService
from relay.db import models as m
from relay.workflows.catalogue import workflow_info

_MAX_RUNS = 200
_MAX_TIMELINE = 500


@dataclass(frozen=True)
class GraphNode:
    """What a definition says about a step that `step_runs` does not store."""

    needs: list[str]
    action: str | None


def definition_graph(text: str | None) -> dict[str, GraphNode]:
    """Read each step's `needs` and `action` through the engine's own DSL, so the two cannot differ.

    Anything unreadable gives an empty graph: the steps still show, without their edges.
    """
    if not text:
        return {}
    try:
        definition = parse_definition(text)
    except (ValueError, TypeError, AttributeError, yaml.YAMLError):
        return {}
    return {step.id: GraphNode(list(step.needs), step.action) for step in definition.flat_steps()}


def subject_label(run: m.WorkflowRun) -> str:
    """Return the run's display label.

    A run started without a name has only an id as its label. The name is looked up when it is
    shown, and never copied into the run, so erasing a person also takes it off the screens.
    """
    context = run.context if isinstance(run.context, dict) else {}
    given = (context.get("trigger") or {}).get("subject_label")
    label = str(context.get("subject_label") or f"{run.subject_type} {run.subject_id[:8]}")
    if given and given != run.subject_id:
        return label
    return _name_of_subject(run) or label


def _name_of_subject(run: m.WorkflowRun) -> str | None:
    session = object_session(run)
    if session is None:
        return None
    if run.subject_type == "person":
        person_id = _uuid(run.subject_id)
        person = session.get(m.Person, person_id) if person_id else None
        return person.full_name if person else None
    if run.subject_type == "employee":
        name: str | None = session.scalar(
            select(m.Person.full_name)
            .join(m.Employee, m.Employee.person_id == m.Person.id)
            .where(m.Employee.employee_code == run.subject_id)
        )
        return name
    return None


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def _run_out(run: m.WorkflowRun, total: int, done: int, cost: Decimal) -> RunOut:
    return RunOut(
        id=run.id,
        definition_name=run.definition_name,
        definition_version=run.definition_version,
        subject_label=subject_label(run),
        status=run.status.value,
        started_at=run.started_at,
        completed_at=run.completed_at,
        steps_total=total,
        steps_done=done,
        cost_inr=cost,
        parent_run_id=run.parent_run_id,
    )


def _link(run: m.WorkflowRun) -> RunLinkOut:
    return RunLinkOut(
        id=run.id,
        definition_name=run.definition_name,
        status=run.status.value,
        subject_label=subject_label(run),
    )


def team_subject_ids(session: Session, user: m.User) -> set[str]:
    """Return the employee ids reporting to `user`, for a manager's view of their team."""
    if user.person_id is None:
        return set()
    manager = aliased(m.Employee)
    query = (
        select(m.Employee.id)
        .join(manager, m.Employee.manager_id == manager.id)
        .where(manager.person_id == user.person_id)
    )
    return {str(employee_id) for employee_id in session.scalars(query)}


def about_one_of(run: m.WorkflowRun, employee_ids: set[str]) -> bool:
    """Whether a run is about one of these employees. Runs name their subject in several ways."""
    if run.employee_id is not None:
        return str(run.employee_id) in employee_ids
    return run.subject_type == "employee" and run.subject_id in employee_ids


def list_runs(
    session: Session,
    *,
    status: str | None = None,
    subject_ids: set[str] | None = None,
    workflow: str | None = None,
) -> list[RunOut]:
    """List runs, newest first. `subject_ids` limits them to those employees, `workflow` to one."""
    steps = (
        select(
            m.StepRun.run_id,
            func.count().label("total"),
            func.count().filter(m.StepRun.status == m.StepStatus.SUCCEEDED).label("done"),
        )
        .group_by(m.StepRun.run_id)
        .subquery()
    )
    costs = (
        select(m.CostEvent.run_id, func.sum(m.CostEvent.cost_inr).label("cost"))
        .group_by(m.CostEvent.run_id)
        .subquery()
    )
    query = (
        select(
            m.WorkflowRun,
            func.coalesce(steps.c.total, 0),
            func.coalesce(steps.c.done, 0),
            func.coalesce(costs.c.cost, 0),
        )
        .outerjoin(steps, steps.c.run_id == m.WorkflowRun.id)
        .outerjoin(costs, costs.c.run_id == m.WorkflowRun.id)
        .order_by(m.WorkflowRun.started_at.desc())
        .limit(_MAX_RUNS)
    )
    if workflow is not None:
        query = query.where(m.WorkflowRun.definition_name == workflow)
    if status is not None:
        query = query.where(m.WorkflowRun.status == m.RunStatus(status))
    if subject_ids is not None:
        query = query.where(
            m.WorkflowRun.employee_id.in_([UUID(i) for i in subject_ids])
            | (
                (m.WorkflowRun.subject_type == "employee")
                & m.WorkflowRun.subject_id.in_(subject_ids)
            )
        )
    return [
        _run_out(run, total, done, Decimal(cost))
        for run, total, done, cost in session.execute(query)
    ]


def _error_text(error: dict[str, Any] | None) -> str | None:
    if not error:
        return None
    return str(error.get("reason") or error.get("message") or "Step failed")


def run_detail(session: Session, run: m.WorkflowRun) -> RunDetailOut:
    """Build the run page: graph, per-step explanation and cost, and the audit timeline."""
    definition = session.scalar(
        select(m.WorkflowDefinition).where(
            m.WorkflowDefinition.name == run.definition_name,
            m.WorkflowDefinition.version == run.definition_version,
        )
    )
    graph = definition_graph(definition.yaml if definition else None)
    rows = session.execute(
        select(m.StepRun, m.Decision)
        .outerjoin(m.Decision, m.StepRun.decision_id == m.Decision.id)
        .where(m.StepRun.run_id == run.id)
        .order_by(m.StepRun.created_at)
    ).all()
    cost_rows = session.execute(
        select(m.CostEvent.step_run_id, func.sum(m.CostEvent.cost_inr))
        .where(m.CostEvent.run_id == run.id)
        .group_by(m.CostEvent.step_run_id)
    ).all()
    step_costs = {step_run_id: Decimal(total) for step_run_id, total in cost_rows}
    events = list(
        session.scalars(
            select(m.AuditEvent)
            .where(m.AuditEvent.run_id == run.id)
            .order_by(m.AuditEvent.seq)
            .limit(_MAX_TIMELINE)
        )
    )
    step_names = {step.id: step.step_id for step, _ in rows}
    models: dict[UUID, m.AuditEvent] = {
        event.step_run_id: event
        for event in events
        if event.step_run_id and recorded_version(event, "model_id")
    }

    steps: list[StepOut] = []
    for step, decision in rows:
        node = graph.get(step.step_id, GraphNode([], None))
        model_event = models.get(step.id)
        steps.append(
            StepOut(
                step_id=step.step_id,
                kind=step.kind.value,
                status=step.status.value,
                needs=node.needs,
                attempt=step.attempt,
                human_touched=step.human_touched,
                started_at=step.started_at,
                finished_at=step.finished_at,
                cost_inr=step_costs.get(step.id, Decimal(0)),
                action=node.action,
                decision=StepDecisionOut(
                    effect=decision.effect.value,
                    rule_ids=decision.rule_ids,
                    policy_version=decision.policy_version,
                    reason=decision.reason,
                )
                if decision
                else None,
                model_id=recorded_version(model_event, "model_id") if model_event else None,
                prompt_version=recorded_version(model_event, "prompt_version")
                if model_event
                else None,
                error=_error_text(step.error),
            )
        )
    summary = _run_out(
        run,
        len(rows),
        sum(1 for step, _ in rows if step.status is m.StepStatus.SUCCEEDED),
        sum(step_costs.values(), Decimal(0)),
    )
    parent = session.get(m.WorkflowRun, run.parent_run_id) if run.parent_run_id else None
    children = session.scalars(
        select(m.WorkflowRun)
        .where(m.WorkflowRun.parent_run_id == run.id)
        .order_by(m.WorkflowRun.started_at)
    ).all()
    return RunDetailOut(
        **summary.model_dump(),
        parent=_link(parent) if parent else None,
        children=[_link(child) for child in children],
        steps=steps,
        timeline=[
            TimelineEventOut(
                seq=event.seq,
                ts=event.ts,
                actor_type=event.actor_type.value,
                actor_id=event.actor_id,
                action=event.action,
                effect=event.effect,
                step_id=step_names.get(event.step_run_id) if event.step_run_id else None,
                reasoning=event.reasoning,
            )
            for event in events
        ],
    )


@lru_cache(maxsize=64)
def _context_from(text: str, step_id: str) -> tuple[str, ...]:
    """A step's `context_from`. Keyed on the definition's text, so a stored version cannot go stale."""
    try:
        steps = parse_definition(text).flat_steps()
    except (ValueError, TypeError, AttributeError, yaml.YAMLError):
        return ()
    for step in steps:
        if step.id == step_id and step.task is not None:
            return tuple(step.task.context_from)
    return ()


DefinitionTexts = dict[tuple[str, int], str | None]


def _context_names(
    session: Session, packet: Mapping[str, Any], texts: DefinitionTexts
) -> tuple[str, ...]:
    """What the packet's `context_N` values are, from the version that opened the task.

    `texts` keeps the definitions already read for this request, so a list reads each one once.
    """
    name, _, version = str(packet.get("workflow") or "").partition("@")
    step = packet.get("step")
    if not (name and version.isdigit() and step and any(k.startswith("context_") for k in packet)):
        return ()
    key = (name, int(version))
    if key not in texts:
        texts[key] = session.scalar(
            select(m.WorkflowDefinition.yaml).where(
                m.WorkflowDefinition.name == name, m.WorkflowDefinition.version == key[1]
            )
        )
    text = texts[key]
    return _context_from(text, str(step)) if text else ()


def task_out(
    session: Session,
    task: m.HumanTask,
    step_id: str | None,
    texts: DefinitionTexts | None = None,
    user: m.User | None = None,
) -> TaskOut:
    """Shape a task for the inbox, with what a person needs to decide it.

    `user` is who is looking, to say whether they can open the run behind it.
    """
    names = _context_names(session, task.context_packet or {}, {} if texts is None else texts)
    title, packet = describe(task, names)
    decision = task.decision or {}
    run = session.get(m.WorkflowRun, task.run_id) if task.run_id else None
    return TaskOut(
        id=task.id,
        run_id=task.run_id,
        step_id=step_id,
        kind=task.kind.value,
        action=task.action,
        title=title,
        assignee_role=task.assignee_role,
        status=task.status.value,
        options=list(task.options or []),
        sla_due_at=task.sla_due_at or default_due(task),
        context_packet=packet,
        decision=decision.get("option"),
        reason=task.reason,
        subject=task_subject(session, task, run),
        workflow=workflow_info(run.definition_name).label if run else None,
        created_at=task.created_at,
        decided_at=task.decided_at,
        may_open_run=run is not None and user is not None and _may_open(session, user, run),
    )


def default_due(task: m.HumanTask) -> datetime | None:
    """When a task that belongs to no run is due. Tasks on a run get theirs from the engine."""
    if task.status not in (m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED):
        return None
    return task.created_at + parse_duration(get_config().app.sla_defaults.escalate_after)


def task_subject(session: Session, task: m.HumanTask, run: m.WorkflowRun | None) -> str | None:
    """Who a task is about, in words. A confidential report never names anyone."""
    if task.kind is m.HumanTaskKind.ROUTE_ONLY:
        return None
    if run is not None:
        return subject_label(run)
    packet = task.context_packet or {}
    if packet.get("asked_by"):
        return session.scalar(
            select(m.User.display_name).where(m.User.id == UUID(str(packet["asked_by"])))
        )
    ref = packet.get("candidate_ref")
    if ref is None:
        return None
    return session.scalar(
        select(m.Person.full_name)
        .join(m.Candidate, m.Candidate.person_id == m.Person.id)
        .where(m.Candidate.external_ref == str(ref))
    )


def _may_open(session: Session, user: m.User, run: m.WorkflowRun) -> bool:
    """Whether the run page would open for this person. The page's own check still decides."""
    allowed = PolicyService().policies(session).rbac.permits
    if allowed(list(user.roles), "runs.read"):
        return True
    return allowed(list(user.roles), "runs.read.team") and about_one_of(
        run, team_subject_ids(session, user)
    )


_ENDED_TEXT = {
    m.RunStatus.COMPLETED: "All done: everything this needed is finished.",
    m.RunStatus.FAILED: "This run has been stopped.",
    m.RunStatus.CANCELLED: "This run has been cancelled.",
}


def next_step(session: Session, task: m.HumanTask) -> NextStepOut:
    """What a decided task led to, read from the run as it is now."""
    run = session.get(m.WorkflowRun, task.run_id) if task.run_id else None
    if run is None:
        text = _AFTER_WITHOUT_RUN.get(
            (task.action, str((task.decision or {}).get("option"))), "Your decision is recorded."
        )
        return NextStepOut(summary=text, settled=True)
    waiting = session.scalars(
        select(m.HumanTask)
        .where(
            m.HumanTask.run_id == run.id,
            m.HumanTask.id != task.id,
            m.HumanTask.status.in_((m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)),
        )
        .order_by(m.HumanTask.created_at.desc())
    ).first()
    if waiting is not None:
        title, _ = describe(waiting, ())
        return NextStepOut(
            summary=f"Next: {title}", waiting_on=waiting.assignee_role, run_status=run.status.value
        )
    if run.status in _ENDED_TEXT:
        return NextStepOut(
            summary=_ENDED_TEXT[run.status], run_status=run.status.value, settled=True
        )
    steps = session.scalars(
        select(m.StepRun)
        .where(
            m.StepRun.run_id == run.id,
            m.StepRun.status.in_(
                (m.StepStatus.READY, m.StepStatus.RUNNING, m.StepStatus.WAITING_TIMER)
            ),
        )
        .order_by(m.StepRun.created_at)
    ).all()
    titles = workflow_info(run.definition_name).steps
    busy = [s for s in steps if s.status is not m.StepStatus.WAITING_TIMER]
    for step in [*busy, *steps]:
        name = titles[step.step_id].title if step.step_id in titles else step.step_id
        working = step.status is not m.StepStatus.WAITING_TIMER
        text = f"Relay is working on: {name}" if working else f"Waiting, nobody has to act: {name}"
        return NextStepOut(summary=text, run_status=run.status.value, settled=not working)
    return NextStepOut(summary="Relay is picking up the next step.", run_status=run.status.value)


_AFTER_WITHOUT_RUN = {
    ("hiring.offer.approve", "approve"): "The offer is approved. HR can start onboarding now.",
    ("hiring.offer.approve", "reject"): "The offer is refused. Onboarding can't start with it.",
    (
        "chat.question",
        "acknowledged",
    ): "Closed. Relay does not send your note: reply to them yourself.",
}


def list_tasks(session: Session, user: m.User) -> list[TaskOut]:
    """Return open tasks for the user's roles or assigned to them, most urgent first."""
    query = (
        select(m.HumanTask, m.StepRun.step_id)
        .outerjoin(m.StepRun, m.HumanTask.step_run_id == m.StepRun.id)
        .where(
            m.HumanTask.status.in_((m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)),
            m.HumanTask.assignee_role.in_(user.roles),
            m.HumanTask.assignee_user_id.is_(None) | (m.HumanTask.assignee_user_id == user.id),
        )
        .order_by(case((m.HumanTask.sla_due_at.is_(None), 1), else_=0), m.HumanTask.sla_due_at)
    )
    texts: DefinitionTexts = {}
    shown = [
        task_out(session, task, step_id, texts, user) for task, step_id in session.execute(query)
    ]
    far = datetime.max.replace(tzinfo=UTC)
    return sorted(shown, key=lambda task: task.sla_due_at or far)


# Named columns only: selecting the rows would decrypt 🔒 columns in memory for no reason.
_EMPLOYEE_COLUMNS = (
    m.Employee.id,
    m.Person.full_name,
    m.Employee.employee_code,
    m.Employee.state,
    m.Employee.role_title,
    m.Employee.department,
    m.Employee.last_working_day,
)


def _employee_out(row: Any) -> EmployeeOut:
    return EmployeeOut(
        id=row.id,
        full_name=row.full_name,
        employee_code=row.employee_code,
        state=row.state.value,
        role_title=row.role_title,
        department=row.department,
        last_working_day=row.last_working_day,
    )


def list_employees(session: Session) -> list[EmployeeOut]:
    """List employees by name."""
    rows = session.execute(
        select(*_EMPLOYEE_COLUMNS)
        .join(m.Person, m.Employee.person_id == m.Person.id)
        .order_by(m.Person.full_name)
        .limit(_MAX_RUNS)
    )
    return [_employee_out(row) for row in rows]


def data_request_export(session: Session, request_id: UUID) -> tuple[UUID, dict[str, Any]] | None:
    """The person id and opened access export of a data request, or None if none was built."""
    row = session.get(m.DataRequest, request_id)
    if row is None or row.run_id is None:
        return None
    run = session.get(m.WorkflowRun, row.run_id)
    package = ((run.context if run else {}).get("ctx") or {}).get("export", {}).get("package")
    if package is None:
        return None
    opened: dict[str, Any] = unseal(package)
    return row.person_id, opened


def list_data_requests(session: Session, person_id: UUID | None) -> list[DataRequestRowOut]:
    """DPDP requests, newest first: everyone's, or one person's when `person_id` is given."""
    query = (
        select(m.DataRequest, m.Person.full_name)
        .join(m.Person, m.Person.id == m.DataRequest.person_id)
        .order_by(m.DataRequest.created_at.desc())
    )
    if person_id is not None:
        query = query.where(m.DataRequest.person_id == person_id)
    return [
        DataRequestRowOut(
            id=r.id,
            type=r.type.value,
            status=r.status,
            run_id=r.run_id,
            person_name=name,
            created_at=r.created_at,
        )
        for r, name in session.execute(query)
    ]


def employee_detail(session: Session, employee_id: UUID) -> EmployeeDetailOut | None:
    """Build an employee's record. Document contents and 🔒 columns are never selected."""
    row = session.execute(
        select(*_EMPLOYEE_COLUMNS, m.Employee.person_id)
        .join(m.Person, m.Employee.person_id == m.Person.id)
        .where(m.Employee.id == employee_id)
    ).first()
    if row is None:
        return None
    person_id = row.person_id
    lifecycle = session.execute(
        select(m.LifecycleEvent.id, m.LifecycleEvent.event_type, m.LifecycleEvent.created_at)
        .where(m.LifecycleEvent.employee_id == employee_id)
        .order_by(m.LifecycleEvent.created_at)
    )
    documents = session.execute(
        select(m.Document.id, m.Document.category, m.Document.retention_until).where(
            m.Document.person_id == person_id
        )
    )
    consents = session.execute(
        select(m.Consent.purpose_id, m.Consent.notice_version, m.Consent.withdrawn_at).where(
            m.Consent.person_id == person_id
        )
    )
    requests = session.execute(
        select(
            m.DataRequest.id, m.DataRequest.type, m.DataRequest.status, m.DataRequest.run_id
        ).where(m.DataRequest.person_id == person_id)
    )
    # Onboarding knows the employee by id inside its context; exit by employee code.
    keys = {str(employee_id), *([row.employee_code] if row.employee_code else [])}
    runs = session.scalars(
        select(m.WorkflowRun)
        .where(
            (m.WorkflowRun.subject_id.in_(keys))
            | (m.WorkflowRun.context["ctx"]["employee"]["employee_id"].astext == str(employee_id))
            | (m.WorkflowRun.context["ctx"]["employee_id"].astext == str(employee_id))
        )
        .order_by(m.WorkflowRun.started_at)
    ).all()
    return EmployeeDetailOut(
        **_employee_out(row).model_dump(),
        runs=[_link(run) for run in runs],
        lifecycle=[
            LifecycleOut(id=r.id, event_type=r.event_type, at=r.created_at) for r in lifecycle
        ],
        documents=[
            DocumentOut(id=r.id, category=r.category.value, retention_until=r.retention_until)
            for r in documents
        ],
        consents=[
            ConsentOut(
                purpose_id=r.purpose_id,
                notice_version=r.notice_version,
                withdrawn_at=r.withdrawn_at,
            )
            for r in consents
        ],
        data_requests=[
            EmployeeRequestOut(id=r.id, type=r.type.value, status=r.status, run_id=r.run_id)
            for r in requests
        ],
    )


def sent_payload(session: Session, event: m.AuditEvent) -> m.ModelPayload | None:
    """Return the masked text an event's step sent to a model, or None if it sent nothing.

    Early events have no link, so the text is found by step: the last one sent before the event.
    """
    ref = event.masked_payload_ref
    used_model = (
        recorded_version(event, "model_id") or event.data.get("task_kind") == "low_confidence"
    )
    if ref is None and used_model and event.run_id and event.step_run_id:
        ref = last_sent_payload(session, event.run_id, event.step_run_id, before=event.ts)
    return session.get(m.ModelPayload, ref) if ref else None
