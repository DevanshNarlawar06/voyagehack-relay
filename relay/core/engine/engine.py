"""Durable workflow interpreter on Postgres (PRD 7.2, 11).

The orchestrator is plain code, never an LLM. One `Engine` per worker process; any number of
workers can run against the same database:

- `tick()` = one scheduler pass: release paused steps whose kill switch is gone, reclaim expired
  leases, fire due timers, then lease READY steps with `FOR UPDATE SKIP LOCKED` and execute them.
- Every step builds its `ActionRequest` in `_request()` and calls `authorize()` before doing
  anything; the `decisions` row id is stored on the step (PRD 6.2).
- Connector side effects go through the idempotency ledger; the pending row is committed before
  the external call (PRD 11.5).
- Transitions that touch a run lock its `workflow_runs` row, so parallel branches finishing on
  two workers cannot race the run's completion.

Metrics contract (from WP2, PR #27): `human_touched` on any step a non-subject human acted on;
`subject_actions` + `started_at`/`finished_at` on subject waits; `step_run_id` on every task;
`allocate_infra` on completion; child runs carry `parent_run_id`.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, object_session, sessionmaker

from relay.config import get_config
from relay.core.audit.writer import (
    VERSION_FIELDS,
    AuditEntry,
    append_event,
    last_sent_payload,
    policy_audit_hook,
)
from relay.core.cost.writer import allocate_infra
from relay.core.dsl.model import (
    HumanTaskSpec,
    ProblemSpec,
    Step,
    WorkflowDefinition,
    parse_duration,
)
from relay.core.engine.outcomes import steps_between, unmet
from relay.core.engine.ports import ConnectorPort, ConnectorResultLike, EngineDeps
from relay.core.engine.sealed import is_sealed, unseal
from relay.core.errors import (
    ConflictError,
    LowConfidence,
    OutcomeMissing,
    PermanentError,
    PolicyDenied,
    RelayStepError,
    TransientError,
)
from relay.core.ledger import ledger
from relay.core.policy import ActionRequest, Actor, Decision, PolicyService, SubjectRef, cel
from relay.core.registry.store import DefinitionStore
from relay.db import models as m

log = logging.getLogger(__name__)

TERMINAL_OK = {m.StepStatus.SUCCEEDED, m.StepStatus.SKIPPED}
TERMINAL = TERMINAL_OK | {m.StepStatus.FAILED}
OPEN_TASK = (m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)
RUN_ENDED = (m.RunStatus.CANCELLED, m.RunStatus.COMPLETED, m.RunStatus.FAILED)
# Steps a human task can still act on. RUNNING is excluded: a worker holds the lease.
DECIDABLE = {
    m.StepStatus.WAITING_HUMAN,
    m.StepStatus.WAITING_TIMER,
    m.StepStatus.PARKED,
    m.StepStatus.RETRY_SCHEDULED,
    m.StepStatus.PAUSED,
}
EXCEPTION_OPTIONS = ["retry", "override", "fail"]
ESCALATION_OPTIONS = ["chase", "override", "fail"]
ESCALATION_ACTION = "sla.escalation"
FOLLOW_UP_ACTION = "run.follow_up"  # what is left to do after a run stopped for good
DEFAULT_PROBLEM = ProblemSpec()
# A refused permission or approval can be put right and tried again, never skipped.
AFTER_DENIAL = ("retry", "ask_again", "choose_another", "fail")
AFTER_REFUSAL = (*AFTER_DENIAL, "record_exception")
NEEDS_REASON = ("reject", "fail", "override", "record_exception", "defer", "close")
# Tasks that decide the step's own action, as opposed to what to do about a problem with it.
DECISION_TASKS = (m.HumanTaskKind.RESERVED_DECISION, m.HumanTaskKind.APPROVAL)
ANALYST = "exception_analyst"
# What a skill's step leaves on its audit event, in columns of their own.
STAMP_FIELDS = (*VERSION_FIELDS, "masked_payload_ref")
ANALYSE_ACTION = "exception.analyse"
ANALYSED_TASKS = {
    m.HumanTaskKind.CONFLICT,
    m.HumanTaskKind.LOW_CONFIDENCE,
    m.HumanTaskKind.OUTAGE,
    m.HumanTaskKind.EXCEPTION,
}
APPROVAL_OPTIONS = ["approve", "reject"]
ENGINE_ACTOR = Actor(type="system", id="engine", roles=["system"])
DEFAULT_POOL = "pool:hr_ops"


class TriggerRefused(ValueError):
    """A run could not start, e.g. the required human decision is missing (audited as DENY)."""

    def __init__(self, reason: str, entry: AuditEntry | None = None) -> None:
        """Keep the audit entry, which is written once the refused start is rolled back."""
        super().__init__(reason)
        self.entry = entry


@dataclass(frozen=True)
class EventResult:
    """The runs an event led to. `existing` are the ones that were already there."""

    run_ids: list[uuid.UUID]
    existing: list[uuid.UUID]


class EventReused(ValueError):
    """An event id came back with different contents, so it is not the same event."""


class TaskDecisionRefused(ValueError):
    """The user may not decide this task, or the option is invalid."""


@dataclass(frozen=True)
class TickResult:
    reclaimed: int = 0
    resumed: int = 0
    timers: int = 0
    executed: int = 0
    analysed: int = 0

    @property
    def busy(self) -> bool:
        """True if this pass did any work."""
        return bool(self.reclaimed or self.resumed or self.timers or self.executed or self.analysed)


class Engine:
    """Starts runs, executes steps and applies human decisions."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        deps: EngineDeps,
        *,
        policy: PolicyService | None = None,
        definitions: DefinitionStore | None = None,
        worker_id: str | None = None,
        lease_seconds: int | None = None,
    ) -> None:
        """Bind a session factory and the outside world."""
        cfg = get_config()
        self.sessions = sessions
        self.deps = deps
        self.policy = policy or PolicyService(
            audit=policy_audit_hook, confidence_thresholds=deps.confidence_thresholds
        )
        self.definitions = definitions or DefinitionStore()
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.lease = timedelta(seconds=lease_seconds or cfg.app.engine.lease_seconds)

    # ================================================================ starting runs

    def handle_event(
        self,
        event: str,
        payload: Mapping[str, Any],
        *,
        actor: str,
        subject_id: str,
        parent_run_id: uuid.UUID | None = None,
    ) -> list[uuid.UUID]:
        """Start every active workflow triggered by `event`. Returns the run ids, including a run
        that was already there for the same business event."""
        return self.receive_event(
            event, payload, actor=actor, subject_id=subject_id, parent_run_id=parent_run_id
        ).run_ids

    def receive_event(
        self,
        event: str,
        payload: Mapping[str, Any],
        *,
        actor: str,
        subject_id: str,
        event_id: str | None = None,
        parent_run_id: uuid.UUID | None = None,
    ) -> EventResult:
        """`handle_event`, also saying which runs already existed.

        With an `event_id` (a webhook's delivery id, say) a repeat returns the first answer. The
        receipt and the runs are one transaction, so a crash leaves both or neither.
        """
        body = {"payload": dict(payload), "subject_id": subject_id}
        with self._starting() as s:
            receipt = None
            if event_id is not None:
                digest = ledger.request_hash(body)
                fresh = s.scalar(
                    insert(m.EventReceipt)
                    .values(event=event, event_id=event_id, request_hash=digest, run_ids=[])
                    .on_conflict_do_nothing()
                    .returning(m.EventReceipt.id)
                )
                receipt = s.scalars(
                    select(m.EventReceipt).where(
                        m.EventReceipt.event == event, m.EventReceipt.event_id == event_id
                    )
                ).one()
                if receipt.request_hash != digest:
                    raise EventReused("this event id was already used for a different event")
                if fresh is None:
                    known = [uuid.UUID(r) for r in receipt.run_ids]
                    for run_id in known:
                        self._audit_duplicate(s, run_id, actor, {"event_id": event_id})
                    return EventResult(known, known)
            started = [
                self._start_run_in(
                    s, wf.name, payload, actor=actor, subject_id=subject_id, parent_run_id=parent_run_id
                )
                for wf in self.definitions.active_for_event(s, event)
            ]  # fmt: skip
            if receipt is not None:
                receipt.run_ids = [str(run_id) for run_id, _ in started]
            return EventResult(
                [r for r, _ in started], [r for r, created in started if not created]
            )

    def start_run(
        self,
        name: str,
        payload: Mapping[str, Any],
        *,
        actor: str,
        subject_id: str,
        parent_run_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Start the active version of workflow `name` for `subject_id`, or return the run already
        there for the same business event."""
        with self._starting() as s:
            return self._start_run_in(
                s, name, payload, actor=actor, subject_id=subject_id, parent_run_id=parent_run_id
            )[0]

    @contextmanager
    def _starting(self) -> Iterator[Session]:
        """A transaction for starting runs. A refused start leaves only its audit entry."""
        try:
            with self.sessions.begin() as s:
                yield s
        except TriggerRefused as refused:
            if refused.entry is not None:
                with self.sessions.begin() as s:
                    append_event(s, refused.entry)
            raise

    def _audit_duplicate(
        self, s: Session, run_id: uuid.UUID, actor: str, data: Mapping[str, Any]
    ) -> None:
        """Record on the first run that a second one was asked for and not started."""
        run = s.get(m.WorkflowRun, run_id)
        if run is not None:
            wf = self.definitions.get(s, run.definition_name, run.definition_version)
            self._audit(
                s, wf, run, None, "run.duplicate_prevented", data={"asked_by": actor, **data}
            )

    def _start_run_in(
        self,
        s: Session,
        name: str,
        payload: Mapping[str, Any],
        *,
        actor: str,
        subject_id: str,
        parent_run_id: uuid.UUID | None = None,
    ) -> tuple[uuid.UUID, bool]:
        """Start a run inside the caller's transaction. Returns its id and whether it is new."""
        now = self.deps.clock()
        trigger = dict(payload)
        wf = self.definitions.active(s, name)
        if wf.trigger.require_decision:
            self._require_decision(s, wf, trigger, actor, subject_id)
        act = {"trigger": trigger, "now": now.isoformat(), "ctx": {}}
        key = str(cel.evaluate_py(wf.unique.key, act)) if wf.unique else None
        if key is not None:
            # Two requests at once: the second waits here, then finds the first one's run. The
            # unique index is the backstop for anything that does not come through this method.
            s.execute(
                select(func.pg_advisory_xact_lock(func.hashtext(f"relay.run:{wf.name}:{key}")))
            )
            existing = s.scalar(
                select(m.WorkflowRun.id).where(
                    m.WorkflowRun.definition_name == wf.name,
                    m.WorkflowRun.business_key == key,
                    m.WorkflowRun.status.not_in((m.RunStatus.FAILED, m.RunStatus.CANCELLED)),
                )
            )
            if existing is not None:
                self._audit_duplicate(s, existing, actor, {"workflow": wf.name})
                return existing, False
        ctx = {k: cel.evaluate_py(expr, act) for k, expr in wf.context.items()}
        run = m.WorkflowRun(
            definition_name=wf.name,
            definition_version=wf.version,
            subject_type=wf.subject,
            subject_id=subject_id,
            status=m.RunStatus.RUNNING,
            context={
                "ctx": ctx,
                "trigger": trigger,
                "sla": {"reminders": 0},
                "subject_label": str(
                    trigger.get("subject_label") or f"{wf.subject} {subject_id[:8]}"
                ),
            },
            started_by_actor=actor,
            started_at=now,
            trace_id=uuid.uuid4().hex,
            parent_run_id=parent_run_id,
            business_key=key,
        )
        s.add(run)
        s.flush()
        self._link_employee(run, wf)
        for step in wf.flat_steps():
            s.add(m.StepRun(run_id=run.id, step_id=step.id, kind=m.StepKind(step.kind)))
        s.flush()
        self._audit(s, wf, run, None, "run.started", data={"actor": actor})
        self._advance(s, run, wf)
        return run.id, True

    def _link_employee(self, run: m.WorkflowRun, wf: WorkflowDefinition) -> None:
        """Fill `employee_id` once the run knows which employee record it is about."""
        if run.employee_id is None and wf.employee_id:
            try:
                found = cel.evaluate_py(wf.employee_id, self._activation(run, self.deps.clock()))
            except cel.CelError:
                return  # not known yet
            try:
                employee_id = uuid.UUID(str(found))
            except ValueError:
                return  # not a record id: the step that needs the record will say so
            session = object_session(run)
            if session is not None and session.get(m.Employee, employee_id) is not None:
                run.employee_id = employee_id

    def _require_decision(
        self,
        s: Session,
        wf: WorkflowDefinition,
        trigger: dict[str, Any],
        actor: str,
        subject_id: str,
    ) -> None:
        """The trigger must point at a decided, approving human task for the required action,
        decided by a user holding the approver role (PRD 5.1 step 0)."""
        action = wf.trigger.require_decision
        assert action is not None
        task_id = trigger.get("decision_task_id")
        task = s.get(m.HumanTask, uuid.UUID(str(task_id))) if task_id else None
        approver = self.policy.policies(s).reserved_approver(action)
        problem = None
        if task is None:
            problem = f"no recorded {action} decision"
        elif task.action != action or task.status is not m.HumanTaskStatus.DECIDED:
            problem = f"task {task.id} is not a decided {action}"
        elif (task.decision or {}).get("option") not in ("approve", "approved"):
            problem = f"{action} was not approved"
        else:
            user = s.get(m.User, task.decided_by) if task.decided_by else None
            if user is None or approver not in user.roles:
                problem = f"{action} was not decided by a holder of {approver}"
        if problem:
            raise TriggerRefused(
                problem,
                AuditEntry(
                    actor_type=m.ActorType.SYSTEM,
                    actor_id="engine",
                    on_behalf_of=actor,
                    action=f"run.refused:{wf.name}",
                    subject_type=wf.subject,
                    subject_id=subject_id,
                    effect="DENY",
                    workflow_def_version=f"{wf.name}@{wf.version}",
                    reasoning=problem,
                ),
            )

    # ================================================================ scheduler

    def tick(self, max_steps: int = 10) -> TickResult:
        """One scheduler pass. Kill switches are re-read first, so a switch set by anyone
        applies at the very next step boundary (PRD 6.9, 12.6)."""
        with self.sessions.begin() as s:
            self.policy.kill_switches(s, fresh=True)
        resumed = self._resume_paused()
        reclaimed = self._reap()
        timers = self._fire_timers()
        executed = 0
        for step_run_id in self._lease(max_steps):
            self._execute(step_run_id)
            executed += 1
        analysed = self._analyse_pending()
        return TickResult(reclaimed, resumed, timers, executed, analysed)

    def run_until_idle(self, max_passes: int = 1000) -> int:
        """Tick until a pass does nothing (simulation and tests). Returns passes made."""
        for i in range(max_passes):
            if not self.tick().busy:
                return i + 1
        raise RuntimeError("engine did not become idle")

    def _lease(self, n: int) -> list[uuid.UUID]:
        now = self.deps.clock()
        with self.sessions.begin() as s:
            ids = list(
                s.scalars(
                    select(m.StepRun.id)
                    .where(
                        or_(
                            m.StepRun.status == m.StepStatus.READY,
                            and_(
                                m.StepRun.status == m.StepStatus.RETRY_SCHEDULED,
                                m.StepRun.next_attempt_at <= now,
                            ),
                        )
                    )
                    .order_by(m.StepRun.created_at)
                    .limit(n)
                    .with_for_update(skip_locked=True)
                )
            )
            if ids:
                s.execute(
                    update(m.StepRun)
                    .where(m.StepRun.id.in_(ids))
                    .values(
                        status=m.StepStatus.RUNNING,
                        lease_owner=self.worker_id,
                        lease_expires_at=now + self.lease,
                    )
                )
            return ids

    def _reap(self) -> int:
        """Expired leases go back to READY; reclaiming is not a failure (attempt unchanged)."""
        now = self.deps.clock()
        with self.sessions.begin() as s:
            res = s.execute(
                update(m.StepRun)
                .where(m.StepRun.status == m.StepStatus.RUNNING, m.StepRun.lease_expires_at < now)
                .values(status=m.StepStatus.READY, lease_owner=None, lease_expires_at=None)
                .returning(m.StepRun.id)
            )
            return len(res.all())

    def _resume_paused(self) -> int:
        resumed = 0
        with self.sessions.begin() as s:
            paused = list(
                s.scalars(
                    select(m.StepRun)
                    .where(m.StepRun.status == m.StepStatus.PAUSED)
                    .with_for_update(skip_locked=True)
                )
            )
            if not paused:
                return 0
            kills = self.policy.kill_switches(s, fresh=True)
            for sr in paused:
                run = s.get(m.WorkflowRun, sr.run_id)
                assert run is not None
                wf = self.definitions.get(s, run.definition_name, run.definition_version)
                if kills.hit(self._request(s, run, wf, wf.step(sr.step_id), sr, {})) is None:
                    sr.status = sr.paused_from or m.StepStatus.READY
                    sr.paused_from = None
                    resumed += 1
                    self._audit(s, wf, run, sr, "step.resumed")
                    self._advance(s, run, wf)
        return resumed

    # ================================================================ executing a step

    def _execute(self, step_run_id: uuid.UUID) -> None:
        try:
            self._execute_inner(step_run_id)
        except Exception:  # never let one step kill the worker loop
            log.exception("step %s crashed the executor; lease will expire and retry", step_run_id)

    def _execute_inner(self, step_run_id: uuid.UUID) -> None:
        with self.sessions() as s:
            sr = s.get(m.StepRun, step_run_id)
            if (
                sr is None
                or sr.status is not m.StepStatus.RUNNING
                or sr.lease_owner != self.worker_id
            ):
                return
            run = s.get(m.WorkflowRun, sr.run_id)
            assert run is not None
            wf = self.definitions.get(s, run.definition_name, run.definition_version)
            if run.status in RUN_ENDED:
                # The run was cancelled or failed after this step was queued: no side effects.
                sr.lease_owner = None
                self._set_status(
                    s, wf, run, sr, m.StepStatus.SKIPPED, data={"reason": f"run {run.status}"}
                )
                s.commit()
                return
            step = wf.step(sr.step_id)
            now = self.deps.clock()
            if sr.started_at is None:
                sr.started_at = now
            try:
                # `accepted` is what a person accepted as it is, for a step run again for that.
                accepted = {"accepted": (sr.input or {}).get("accepted")}
                inputs = self._eval_map(step.inputs, run, now, accepted)
                attrs = self._eval_map(step.attributes, run, now)
            except cel.CelError as exc:
                self._on_error(s, run, wf, step, sr, PermanentError(f"bad expression: {exc}"))
                s.commit()
                return
            decision = self._authorize(s, run, wf, step, sr, attrs)
            if decision is None:
                s.commit()
                return
            try:
                if step.kind == "rule":
                    self._run_rule(s, run, wf, step, sr, inputs)
                elif step.kind == "connector":
                    self._run_connector(s, run, wf, step, sr, inputs)
                elif step.kind == "skill":
                    self._run_skill(s, run, wf, step, sr, inputs, attrs)
                elif step.kind == "human":
                    self._open_human_step(s, run, wf, step, sr, decision)
                else:
                    self._start_wait(s, run, wf, step, sr, now)
            except RelayStepError as exc:
                s.rollback()
                self._reload_and_fail(step_run_id, exc)
                return
            except Exception as exc:  # unknown -> transient (PRD 11.4)
                log.warning("step %s raised %s", sr.step_id, type(exc).__name__)
                s.rollback()
                unexpected = {"unexpected": not isinstance(exc, OSError)}
                self._reload_and_fail(
                    step_run_id, TransientError(type(exc).__name__, data=unexpected)
                )
                return
            s.commit()

    def _reload_and_fail(self, step_run_id: uuid.UUID, exc: RelayStepError) -> None:
        with self.sessions.begin() as s:
            sr = s.get(m.StepRun, step_run_id, with_for_update=True)
            if (
                sr is None
                or sr.status is not m.StepStatus.RUNNING
                or sr.lease_owner != self.worker_id  # another worker has taken the step over
            ):
                return
            run = s.get(m.WorkflowRun, sr.run_id)
            assert run is not None
            wf = self.definitions.get(s, run.definition_name, run.definition_version)
            self._on_error(s, run, wf, wf.step(sr.step_id), sr, exc)

    # ---------------------------------------------------------------- authorize

    def _request(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        attrs: Mapping[str, Any],
        actor: Actor | None = None,
    ) -> ActionRequest:
        """The ONLY place an ActionRequest for a step is built (issue #32: kill-switch fields are
        always filled from the run and step)."""
        consented = list(run.context.get("ctx", {}).get("consented_purposes") or [])
        approved_by = (sr.input or {}).get("approved_by")
        if actor is None and approved_by:
            actor = self._user_actor(s, uuid.UUID(approved_by))
        principal_roles = None
        if actor is None and step.kind == "skill":
            # PRD 6.7: an agent may do only what both its principal and its skill allow.
            skill = self.deps.skills.get(step.uses or "")
            actor = Actor(
                type="agent",
                id=f"skill:{step.uses}",
                allowed_actions=list(skill.allowed_actions) if skill else [],
            )
            principal_roles = list(ENGINE_ACTOR.roles)
        return ActionRequest(
            action=step.action,
            actor=actor or ENGINE_ACTOR,
            on_behalf_of=DEFAULT_POOL,
            principal_roles=principal_roles,
            subject=SubjectRef(type=run.subject_type, id=run.subject_id),
            resource={"inputs": sorted(step.inputs)},  # names only: no PII in decisions
            attributes={**attrs, "consented_purposes": consented},
            run_id=run.id,
            step_id=step.id,
            workflow=wf.name,
            skill=step.uses if step.kind == "skill" else None,
            connector=(step.uses or "").partition(".")[0] if step.kind == "connector" else None,
        )

    def _user_actor(self, s: Session, user_id: uuid.UUID) -> Actor:
        user = s.get(m.User, user_id)
        if user is None:
            raise PermanentError("approving user no longer exists")
        return Actor(type="human", id=str(user.id), roles=list(user.roles))

    def _authorize(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        attrs: Mapping[str, Any],
    ) -> Decision | None:
        """Authorize; returns the decision if execution may proceed, else applies the outcome."""
        req = self._request(s, run, wf, step, sr, attrs)
        decision, decision_id = self.policy.authorize(s, req)
        sr.decision_id = decision_id
        if decision.effect == "ALLOW":
            return decision
        if decision.is_kill_switch:
            sr.paused_from = m.StepStatus.READY
            self._set_status(s, wf, run, sr, m.StepStatus.PAUSED, decision=decision)
            run.status = m.RunStatus.PAUSED
            return None
        if decision.effect == "DENY":
            sr.error = {
                "type": "PolicyDenied",
                "reason": decision.reason,
                "rule_ids": decision.rule_ids,
            }
            if step.on_failure == "fail":
                self._set_status(s, wf, run, sr, m.StepStatus.FAILED, decision=decision)
                self._advance(s, run, wf)
                return None
            self._open_problem(
                s, run, wf, step, sr, kind=m.HumanTaskKind.EXCEPTION, allowed=AFTER_DENIAL,
                packet={"reason": decision.reason, "rule_ids": decision.rule_ids, "denied": True},
            )  # fmt: skip
            return None
        # REQUIRE_HUMAN
        if step.kind == "human":
            return decision  # a human step is the human decision itself
        kind = (
            m.HumanTaskKind.RESERVED_DECISION
            if "reserved" in decision.rule_ids
            else m.HumanTaskKind.LOW_CONFIDENCE
            if "confidence_gate" in decision.rule_ids
            else m.HumanTaskKind.APPROVAL
        )
        assert decision.approver_role is not None
        self._open_task(
            s, run, wf, step, sr, kind=kind, action=step.action, role=decision.approver_role,
            options=APPROVAL_OPTIONS,
            packet={"reason": decision.reason, "rule_ids": decision.rule_ids, "attributes": dict(attrs)},
        )  # fmt: skip
        return None

    # ---------------------------------------------------------------- step kinds

    def _finish(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        result: Mapping[str, Any],
        *,
        human_touched: bool = False,
        extra: Mapping[str, Any] | None = None,
        lenient: bool = False,
    ) -> None:
        """Mark SUCCEEDED, bind outputs into ctx, advance the run. `lenient` binds null for an
        output the result does not have, when a person closed the step without its result."""
        now = self.deps.clock()
        result_py = dict(result)
        act = self._activation(run, now) | {"result": result_py}
        ctx = dict(run.context.get("ctx", {}))
        for key, expr in step.outputs.items():
            try:
                ctx[key] = cel.evaluate_py(expr, act)
            except cel.CelError:
                if not lenient:
                    raise
                ctx[key] = None
        run.context = {**run.context, "ctx": ctx}
        self._link_employee(run, wf)
        sr.output = result_py
        sr.finished_at = now
        sr.human_touched = sr.human_touched or human_touched
        sr.lease_owner = None
        self._set_status(s, wf, run, sr, m.StepStatus.SUCCEEDED, data=dict(extra or {}))
        self._advance(s, run, wf)

    def _run_rule(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        inputs: dict[str, Any],
    ) -> None:
        assert step.uses is not None
        fn = self.deps.rules.get(step.uses)
        if fn is None:
            raise PermanentError(f"unknown rule {step.uses}")
        result = fn(**inputs)
        self._require_expected(run, step, result)
        self._finish(s, run, wf, step, sr, result)

    def _require_expected(self, run: m.WorkflowRun, step: Step, result: Mapping[str, Any]) -> None:
        """Raise unless the step's result shows what the workflow expects of it."""
        if step.expect is None:
            return
        act = self._activation(run, self.deps.clock()) | {"result": dict(result)}
        if not cel.evaluate_bool(step.expect.that, act):
            raise OutcomeMissing(step.expect.problem)

    def _confirm(self, run: m.WorkflowRun, step: Step, result: Mapping[str, Any]) -> dict[str, Any]:
        """Read the other system back. Raises `OutcomeMissing` unless it shows the result.

        Returns what was checked, which the step keeps as its evidence. It holds no values.
        """
        check = step.confirm
        if check is None:
            return {}
        act = self._activation(run, self.deps.clock()) | {"result": dict(result)}
        try:
            conn, op = self.deps.connector_op(check.uses)
        except KeyError as exc:
            raise PermanentError(str(exc.args[0])) from None
        inputs = {k: cel.evaluate_py(e, act) for k, e in check.inputs.items()}
        if check.expect is not None:
            found = asyncio.run(conn.call(op, unseal(inputs), idempotency_key=f"read:{run.id}"))
            read = {"external_id": found.external_id, **found.response}
            if not cel.evaluate_bool(check.expect, {**act, "result": read}):
                raise OutcomeMissing(check.problem)
        if check.equals:
            expected = unseal({k: cel.evaluate_py(e, act) for k, e in check.equals.items()})
            same = asyncio.run(self._matches(conn, op, unseal(inputs), expected))
            if same is None or not all(same.values()):
                wrong = sorted(k for k, ok in (same or {}).items() if not ok)
                raise OutcomeMissing(check.problem, data={"differs": wrong})
        return {"confirmed": {"by": check.uses, "at": self.deps.clock().isoformat()}}

    @staticmethod
    async def _matches(
        conn: ConnectorPort, op: str, payload: dict[str, Any], expected: Mapping[str, Any]
    ) -> dict[str, bool] | None:
        compare = getattr(conn, "matches", None)
        if compare is None:
            raise PermanentError(f"{conn.name} cannot compare values")
        found: dict[str, bool] | None = await compare(op, payload, expected)
        return found

    def _run_connector(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        inputs: dict[str, Any],
    ) -> None:
        assert step.uses is not None
        try:
            conn, op = self.deps.connector_op(step.uses)
        except KeyError as exc:
            raise PermanentError(str(exc.args[0])) from None
        key = ledger.step_key(run, step, sr.round)
        side_effect = conn.ops()[op].side_effect
        result: ConnectorResultLike | None = None
        replay: dict[str, Any] | None = None
        if side_effect:
            entry = ledger.claim(s, key, conn.name, op, inputs)
            s.commit()  # the pending row must be durable before we call out (PRD 11.5)
            if entry.status is m.LedgerStatus.SUCCEEDED:
                replay = {"external_id": entry.external_id, **(entry.response or {})}
            elif entry.status is m.LedgerStatus.FAILED_PERMANENT:
                raise PermanentError(f"{step.uses} already failed permanently")
            elif not entry.fresh:
                result = asyncio.run(conn.reconcile(op, key, unseal(inputs)))
        if replay is None and result is None:
            # Sealed values are opened only here, for the outgoing call (PRD 10.1).
            result = asyncio.run(conn.call(op, unseal(inputs), idempotency_key=key))
        sr = self._relock(s, sr)
        if replay is not None:
            self._require_expected(run, step, replay)
            evidence = self._confirm(run, step, replay)
            replay = {**replay, **evidence}
            self._finish(s, run, wf, step, sr, replay, extra={"replayed": True, **evidence})
            return
        assert result is not None
        out = {"external_id": result.external_id, **result.response}
        if side_effect:
            ledger.complete(
                s,
                key,
                external_id=result.external_id,
                response=dict(result.response),
                at=self.deps.clock(),
            )
        if result.duplicates:
            self._audit(
                s,
                wf,
                run,
                sr,
                "connector.duplicates",
                data={"duplicates": result.duplicates, "connector": step.uses},
            )
        evidence = {}
        if step.confirm is not None:
            s.commit()  # what the other system did is on record before we ask about it
            evidence = self._confirm(run, step, out)
            sr = self._relock(s, sr)
        self._require_expected(run, step, out)
        out = {**out, **evidence}
        self._finish(s, run, wf, step, sr, out, extra={"reconciled": result.reconciled, **evidence})

    def _relock(self, s: Session, sr: m.StepRun) -> m.StepRun:
        """After a commit, re-read the step and confirm we still hold its lease."""
        fresh = s.get(m.StepRun, sr.id, with_for_update=True, populate_existing=True)
        if (
            fresh is None
            or fresh.status is not m.StepStatus.RUNNING
            or fresh.lease_owner != self.worker_id
        ):
            raise TransientError("lease lost during external call")
        run = s.get(m.WorkflowRun, fresh.run_id, populate_existing=True)
        assert run is not None
        return fresh

    def _run_skill(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        inputs: dict[str, Any],
        attrs: dict[str, Any],
    ) -> None:
        assert step.uses is not None
        skill = self.deps.skills.get(step.uses)
        if skill is None:
            raise PermanentError(f"unknown skill {step.uses}")
        # Skills run in process and return masked output, so they may see sealed inputs opened.
        sent_before = last_sent_payload(s, run.id, sr.id)
        out = skill.run(unseal(inputs), run_id=run.id, step_run_id=sr.id)
        versions = {
            "skill_version": out.skill_version,
            "prompt_version": out.prompt_version,
            "model_id": out.model_id,
        }
        # Linked even when the answer was thrown away: the text still left our infrastructure.
        # An earlier attempt's text is not this attempt's.
        sent = last_sent_payload(s, run.id, sr.id)
        stamp = {**versions, "masked_payload_ref": sent if sent != sent_before else None}
        if out.confidence is not None:
            gate = self._request(s, run, wf, step, sr, {**attrs, "confidence": out.confidence})
            decision, decision_id = self.policy.authorize(s, gate)
            sr.decision_id = decision_id
            if decision.effect != "ALLOW":
                sr.output = dict(out.output)
                options, texts = ["accept", "retry", "override", "fail"], {}
                if step.problem is not None:
                    options = [*(o for o in step.problem.options if o != "fail"), "accept", "fail"]
                    texts = self._texts(step.problem, self._activation(run, self.deps.clock()))
                self._open_task(
                    s, run, wf, step, sr, kind=m.HumanTaskKind.LOW_CONFIDENCE, action=step.action,
                    role=decision.approver_role or "hr_ops", options=options,
                    packet={**texts, "reason": decision.reason, "confidence": out.confidence, "proposed": dict(out.output), **versions},
                    stamp=stamp,
                )  # fmt: skip
                return
        self._finish(
            s,
            run,
            wf,
            step,
            sr,
            out.output,
            extra={**stamp, "confidence": out.confidence, "reasoning": out.reasoning},
        )

    def _open_human_step(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        decision: Decision,
    ) -> None:
        assert step.task is not None
        now = self.deps.clock()
        act = self._activation(run, now)
        packet = {
            f"context_{i}": cel.evaluate_py(e, act) for i, e in enumerate(step.task.context_from)
        }
        packet |= self._texts(step.task, act)
        user = cel.evaluate_py(step.task.assignee_user, act) if step.task.assignee_user else None
        reserved = self.policy.policies(s).reserved_approver(step.action) is not None
        self._open_task(
            s, run, wf, step, sr,
            kind=m.HumanTaskKind.RESERVED_DECISION if reserved else m.HumanTaskKind.APPROVAL,
            action=step.action, role=step.task.assignee_role, options=list(step.task.options),
            packet={**packet, "policy_reason": decision.reason},
            user_id=uuid.UUID(str(user)) if user else None,
        )  # fmt: skip

    def _start_wait(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        now: datetime,
    ) -> None:
        sr.lease_owner = None
        if step.until:
            due = datetime.fromisoformat(
                str(cel.evaluate_py(step.until, self._activation(run, now)))
            )
            s.add(m.Timer(step_run_id=sr.id, due_at=due, purpose=m.TimerPurpose.WAIT))
        self._set_status(s, wf, run, sr, m.StepStatus.WAITING_TIMER)
        self._advance(s, run, wf)

    # ---------------------------------------------------------------- errors

    def _on_error(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        exc: RelayStepError,
    ) -> None:
        """Apply the PRD 11.4 error taxonomy."""
        now = self.deps.clock()
        sr.lease_owner = None
        sr.error = {"type": type(exc).__name__, "reason": exc.reason, **exc.data}
        if isinstance(exc, ConflictError):
            sr.error["fields"] = exc.fields
            packet = {"reason": exc.reason, "fields": exc.fields, **self._comparison(exc)}
            self._open_problem(s, run, wf, step, sr, kind=m.HumanTaskKind.CONFLICT, packet=packet,
                               status=m.StepStatus.WAITING_HUMAN)  # fmt: skip
            return
        if isinstance(exc, LowConfidence):
            self._open_problem(s, run, wf, step, sr, kind=m.HumanTaskKind.LOW_CONFIDENCE,
                               packet={"reason": exc.reason}, status=m.StepStatus.WAITING_HUMAN)  # fmt: skip
            return
        retry = step.retry or wf.defaults.retry
        if isinstance(exc, TransientError):
            sr.attempt += 1
            if sr.attempt < retry.max_attempts:
                sr.next_attempt_at = now + retry.delay(sr.attempt)
                self._set_status(
                    s, wf, run, sr, m.StepStatus.RETRY_SCHEDULED, data={"attempt": sr.attempt}
                )
                return
        elif step.uses and step.kind == "connector":
            ledger.fail_permanently(s, ledger.step_key(run, step, sr.round), now)
        if step.on_failure == "fail":
            self._set_status(s, wf, run, sr, m.StepStatus.FAILED)
            self._advance(s, run, wf)
            return
        # An outage is the other system not answering. A mistake in our own code is not one.
        outage = isinstance(exc, TransientError) and not exc.data.get("unexpected")
        self._open_problem(
            s, run, wf, step, sr,
            kind=m.HumanTaskKind.OUTAGE if outage else m.HumanTaskKind.EXCEPTION,
            packet={
                "reason": exc.reason, "attempts": sr.attempt, "missing": exc.data.get("missing"),
                **self._comparison(exc),
            },
            allowed=AFTER_DENIAL if isinstance(exc, PolicyDenied) else exc.data.get("allowed"),
        )  # fmt: skip

    @staticmethod
    def _comparison(exc: RelayStepError) -> dict[str, Any]:
        """The sealed values a person has to compare, if the rule gave any."""
        return {"sealed_facts": exc.data["sealed_facts"]} if "sealed_facts" in exc.data else {}

    # ================================================================ human tasks

    def _texts(self, spec: HumanTaskSpec | ProblemSpec, act: dict[str, Any]) -> dict[str, Any]:
        """The wording and facts the workflow gives for a task. A fact it can't read is left out."""
        facts = {}
        for label, expr in spec.facts.items():
            try:
                facts[label] = cel.evaluate_py(expr, act)
            except cel.CelError:
                continue
        plain = {k: v for k, v in facts.items() if not is_sealed(v)}
        sealed = {k: v for k, v in facts.items() if is_sealed(v)}
        texts: dict[str, Any] = {
            "title": spec.title,
            "help": spec.help,
            "choices": {k: c.model_dump(exclude_none=True) for k, c in spec.choices.items()},
            "facts": plain,
            "sealed_facts": sealed,
        }
        return {k: v for k, v in texts.items() if v}

    def _open_problem(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        *,
        kind: m.HumanTaskKind,
        packet: Mapping[str, Any],
        allowed: Sequence[str] | None = None,
        status: m.StepStatus = m.StepStatus.PARKED,
    ) -> m.HumanTask:
        """The step stopped: give it to whoever the workflow says sorts it out.

        `allowed` limits the options, for instance so that a denial can never be overridden.
        """
        spec = step.problem or DEFAULT_PROBLEM
        options = list(spec.options) if step.problem else list(EXCEPTION_OPTIONS)
        if allowed is not None:
            options = [o for o in options if o in allowed]
        if kind is not m.HumanTaskKind.CONFLICT:
            if spec.override == "rerun" and (allowed is None or "override" not in allowed):
                options = [o for o in options if o != "override"]  # nothing to accept as it is
            if "retry" not in options and (allowed is None or "retry" in allowed):
                options.insert(0, "retry")
        if "fail" not in options:
            options.append("fail")
        act = self._activation(run, self.deps.clock())
        texts = self._texts(spec, act)
        sealed = {**texts.pop("sealed_facts", {}), **dict(packet.get("sealed_facts") or {})}
        packet = {**texts, **{k: v for k, v in packet.items() if v is not None}, "problem": True}
        if sealed:
            packet["sealed_facts"] = sealed
        if "choose_another" in options:
            picks = self._picks(spec, act)
            if picks:
                packet["pick"] = picks
            else:
                options.remove("choose_another")
        return self._open_task(
            s, run, wf, step, sr, kind=kind, action=step.action, role=spec.assignee_role,
            options=options, packet=packet, status=status,
        )  # fmt: skip

    def _picks(self, spec: ProblemSpec, act: dict[str, Any]) -> dict[str, Any] | None:
        """What a person can pick instead, from the rule the workflow names."""
        fn = self.deps.rules.get(spec.pick.uses) if spec.pick else None
        if spec.pick is None or fn is None:
            return None
        try:
            inputs = {k: cel.evaluate_py(e, act) for k, e in spec.pick.inputs.items()}
            choices = list(fn(**inputs)["choices"])
        except (cel.CelError, RelayStepError, KeyError):
            return None
        return {"label": spec.pick.label, "choices": choices} if choices else None

    def _deadline(self, step: Step, role: str) -> tuple[timedelta, str]:
        """How long a task may stay open, and who hears about it after that."""
        cfg = get_config().app.sla_defaults
        if step.sla is not None and step.sla.escalate_delay is not None:
            return step.sla.escalate_delay, step.sla.escalate_to or cfg.escalate_to
        over = cfg.escalate_hr_to if role == cfg.escalate_to else cfg.escalate_to
        return parse_duration(cfg.escalate_after), over

    def _arm_deadline(
        self, s: Session, sr: m.StepRun, step: Step, task: m.HumanTask, now: datetime
    ) -> None:
        """Reminders and an escalation for a task whose step sets none of its own."""
        if step.sla is not None and step.sla.escalate_delay is not None:
            return  # `_arm_sla` did it when the step became ready
        delay, to = self._deadline(step, task.assignee_role)
        about = {"task": str(task.id), "to": to}
        for after in get_config().app.sla_defaults.remind_at:
            s.add(
                m.Timer(
                    step_run_id=sr.id,
                    due_at=now + parse_duration(after),
                    purpose=m.TimerPurpose.SLA_REMINDER,
                    payload={**about, "after": after, "team": task.assignee_role},
                )
            )
        s.add(
            m.Timer(
                step_run_id=sr.id,
                due_at=now + delay,
                purpose=m.TimerPurpose.SLA_ESCALATE,
                payload=about,
            )
        )

    def _open_task(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        *,
        kind: m.HumanTaskKind,
        action: str,
        role: str,
        options: list[str],
        packet: Mapping[str, Any],
        user_id: uuid.UUID | None = None,
        status: m.StepStatus = m.StepStatus.WAITING_HUMAN,
        stamp: Mapping[str, Any] | None = None,
    ) -> m.HumanTask:
        now = self.deps.clock()
        context = {"step": step.id, "workflow": f"{wf.name}@{wf.version}", **packet}
        if kind in ANALYSED_TASKS and ANALYST in self.deps.skills:
            # Summarised on the next tick, outside this transaction: a skill call must never
            # run while the run and step rows are locked (its cost rows reference them).
            context["analysis_pending"] = True
        task = m.HumanTask(
            run_id=run.id, step_run_id=sr.id, kind=kind, action=action, assignee_role=role,
            assignee_user_id=user_id, options=self._offered(s, step, sr, options),
            status=m.HumanTaskStatus.OPEN,
            context_packet=context, sla_due_at=now + self._deadline(step, role)[0],
        )  # fmt: skip
        s.add(task)
        s.flush()
        self._arm_deadline(s, sr, step, task, now)
        sr.lease_owner = None
        self._set_status(
            s,
            wf,
            run,
            sr,
            status,
            data={"task_id": str(task.id), "task_kind": kind.value, **dict(stamp or {})},
        )
        self._advance(s, run, wf)
        return task

    def _analyse_pending(self, limit: int = 10) -> int:
        """Attach `exception_analyst` summaries to tasks opened since the last tick (PRD 22, demo 4).

        Each task is handled in its own short transaction that locks only the task row, so the
        skill's cost and payload rows (written on their own connection) never wait on us.
        """
        done = 0
        for _ in range(limit):
            with self.sessions.begin() as s:
                task = s.scalar(
                    select(m.HumanTask)
                    .where(
                        m.HumanTask.status.in_(OPEN_TASK),
                        m.HumanTask.context_packet["analysis_pending"].as_boolean().is_(True),
                    )
                    .order_by(m.HumanTask.created_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if task is None:
                    break
                packet = dict(task.context_packet or {})
                packet.pop("analysis_pending", None)
                analysis = self._analyse(s, task, packet)
                if analysis is not None:
                    packet["analysis"] = analysis
                task.context_packet = packet
                done += 1
        return done

    def _analyse(
        self, s: Session, task: m.HumanTask, packet: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        """Ask `exception_analyst` for the summary a person sees on the task.

        It acts as an agent (principal ∩ allowlist, with a Decision row like any step) and sees
        only the reason, field names, options and step: no personal data. Any failure is logged
        and the task keeps no summary; the analyst can never block a person's queue.
        """
        skill = self.deps.skills.get(ANALYST)
        run = s.get(m.WorkflowRun, task.run_id) if task.run_id else None
        sr = s.get(m.StepRun, task.step_run_id) if task.step_run_id else None
        if skill is None or run is None or sr is None:
            return None
        req = ActionRequest(
            action=ANALYSE_ACTION,
            actor=Actor(
                type="agent", id=f"skill:{ANALYST}", allowed_actions=list(skill.allowed_actions)
            ),
            on_behalf_of=DEFAULT_POOL,
            principal_roles=list(ENGINE_ACTOR.roles),
            subject=SubjectRef(type=run.subject_type, id=run.subject_id),
            run_id=run.id,
            step_id=sr.step_id,
            workflow=run.definition_name,
            skill=ANALYST,
        )
        try:
            decision, _ = self.policy.authorize(s, req)
            if decision.effect != "ALLOW":
                return None
            out = skill.run(
                {
                    "kind": task.kind.value,
                    "reason": str(packet.get("reason", "")),
                    "fields": list(packet.get("fields") or []),
                    "step": sr.step_id,
                    "options": list(task.options),
                    "facts": {"workflow": run.definition_name, "attempts": sr.attempt},
                },
                run_id=run.id,
                step_run_id=sr.id,
            )
        except Exception:  # never block the task on the analyst
            log.warning("exception_analyst failed for step %s", sr.step_id, exc_info=True)
            return None
        return {
            **dict(out.output),
            "skill_version": out.skill_version,
            "prompt_version": out.prompt_version,
            "model_id": out.model_id,
        }

    def decide_task(
        self,
        task_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        option: str,
        reason: str | None = None,
        output: Mapping[str, Any] | None = None,
    ) -> None:
        """Apply a human decision. The user must be allowed to perform the task's action."""
        now = self.deps.clock()
        with self.sessions.begin() as s:
            task = s.get(m.HumanTask, task_id, with_for_update=True)
            if task is None or task.status not in (
                m.HumanTaskStatus.OPEN,
                m.HumanTaskStatus.CLAIMED,
            ):
                raise TaskDecisionRefused("task is not open")
            if option not in task.options:
                raise TaskDecisionRefused(f"option must be one of {task.options}")
            if option in NEEDS_REASON and not reason:
                raise TaskDecisionRefused(f"a reason is required to {option.replace('_', ' ')}")
            actor = self._user_actor(s, user_id)
            sr = (
                s.get(m.StepRun, task.step_run_id, with_for_update=True)
                if task.step_run_id
                else None
            )
            run = s.get(m.WorkflowRun, task.run_id, with_for_update=True) if task.run_id else None
            if sr is None or run is None:
                raise TaskDecisionRefused("task is not linked to a step")
            wf = self.definitions.get(s, run.definition_name, run.definition_version)
            step = wf.step(sr.step_id)
            # The decider must pass authorize() for the task's action, as themselves.
            if task.kind in DECISION_TASKS:
                req = self._request(s, run, wf, step, sr, {}, actor=actor).model_copy(
                    update={"action": task.action}
                )
            else:
                req = self._request(s, run, wf, step, sr, {}, actor=actor).model_copy(
                    update={"action": "tasks.decide"}
                )
            decision, decision_id = self.policy.authorize(s, req)
            if task.assignee_role not in actor.roles:
                raise TaskDecisionRefused(f"this task is for the {task.assignee_role} role")
            if decision.effect != "ALLOW":
                raise TaskDecisionRefused(f"{actor.id} may not decide this task: {decision.reason}")
            if task.assignee_user_id is not None and task.assignee_user_id != user_id:
                # PRD 2: a task routed to a named human is theirs alone, not the whole role's.
                raise TaskDecisionRefused("this task is assigned to a named person")
            follow_up = task.action == FOLLOW_UP_ACTION
            if not follow_up and (run.status in RUN_ENDED or sr.status not in DECIDABLE):
                raise TaskDecisionRefused(f"the step is {sr.status}, nothing is waiting on this")
            task.status = m.HumanTaskStatus.DECIDED
            task.decision = {"option": option, "output": dict(output or {})}
            task.decided_by = user_id
            task.decided_at = now
            task.reason = reason
            if not follow_up:  # a follow-up is about the run, not the step it stopped at
                sr.decision_id = decision_id
                sr.human_touched = True
                if task.action != ESCALATION_ACTION:
                    self._close_escalations(s, sr)
            self._audit(s, wf, run, sr, "task.decided", actor=actor, effect=option, decision=decision,
                        data={"task_id": str(task.id), "kind": task.kind.value}, reasoning=reason)  # fmt: skip
            if follow_up:
                if option == "restart":
                    self._restart(s, run, wf, f"human:{actor.id}")
                return
            try:
                self._apply_decision(
                    s, run, wf, step, sr, task, option, dict(output or {}), user_id
                )
            except cel.CelError as exc:
                # e.g. an override whose output lacks a field the step's `outputs` read
                raise TaskDecisionRefused(f"the output does not fit this step: {exc}") from None

    def _apply_decision(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        task: m.HumanTask,
        option: str,
        output: dict[str, Any],
        user_id: uuid.UUID,
    ) -> None:
        if task.action == ESCALATION_ACTION:
            self._apply_escalation(s, run, wf, step, sr, option, output, user_id)
            return
        if self._apply_recovery(s, run, wf, step, sr, task, option, output, user_id):
            return
        if step.kind == "human" and task.kind in DECISION_TASKS:
            if step.task is not None and option in step.task.refusals:
                sr.error = {"type": "Refused", "reason": task.reason}
                self._open_problem(s, run, wf, step, sr, kind=m.HumanTaskKind.EXCEPTION,
                                   allowed=AFTER_REFUSAL, packet={"reason": task.reason})  # fmt: skip
                return
            self._finish(
                s,
                run,
                wf,
                step,
                sr,
                # Output first, so it can never overwrite who decided or what they chose.
                {**output, "decision": option, "decided_by": str(user_id)},
                human_touched=True,
            )
            return
        if task.kind in DECISION_TASKS:
            if option == "approve":
                sr.input = {**(sr.input or {}), "approved_by": str(user_id)}
                self._set_status(s, wf, run, sr, m.StepStatus.READY)
            elif option == "reject":
                sr.error = {"type": "Rejected", "reason": task.reason}
                if step.on_failure == "fail":
                    self._fail_step(s, run, wf, sr)
                    return
                self._open_problem(s, run, wf, step, sr, kind=m.HumanTaskKind.EXCEPTION,
                                   allowed=AFTER_REFUSAL,
                                   packet={"reason": f"Approval was refused: {task.reason}"})  # fmt: skip
            else:
                raise TaskDecisionRefused(f"no handler for option {option!r}")
            return
        if option == "accept" and sr.output is not None:
            accepted = {**sr.output, "accepted_by_person": True}
            self._finish(s, run, wf, step, sr, accepted, human_touched=True)
        elif option == "retry":
            unconfirmed = (sr.error or {}).get("type") == OutcomeMissing.__name__
            sr.attempt = 0
            sr.next_attempt_at = None
            sr.error = None
            sr.input = None  # an approval that was refused has to be asked for again
            if step.kind == "connector" and step.uses:
                # The person fixed the data: the side effect may be attempted again (#44.4).
                ledger.reopen(s, ledger.step_key(run, step, sr.round), unconfirmed=unconfirmed)
            self._set_status(s, wf, run, sr, m.StepStatus.READY)
        elif option == "override":
            self._override(s, run, wf, step, sr, output, user_id)
        elif option == "fail":
            self._fail_step(s, run, wf, sr)
        else:
            raise TaskDecisionRefused(f"no handler for option {option!r}")

    def _apply_recovery(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        task: m.HumanTask,
        option: str,
        output: dict[str, Any],
        user_id: uuid.UUID,
    ) -> bool:
        """The options a workflow's `problem` adds. Returns False for any other option."""
        spec = step.problem
        if spec is None:
            return False
        who = {"reason": task.reason, "by": str(user_id), "at": self.deps.clock().isoformat()}
        if option == "ask_again" and spec.ask_again:
            packet = task.context_packet or {}
            asked = {
                "missing": list(packet.get("missing") or packet.get("fields") or []),
                "note": task.reason,
            }
            self._send_back(s, run, wf, step, spec.ask_again, {"asked_again": asked})
        elif option == "choose_another" and spec.choose_from:
            offered = ((task.context_packet or {}).get("pick") or {}).get("choices") or []
            if output.get("value") not in [c["value"] for c in offered]:
                raise TaskDecisionRefused("choose one of the alternatives on this task")
            self._send_back(s, run, wf, step, spec.choose_from, {"picked": output["value"]})
        elif option == "record_exception":
            self._audit(s, wf, run, sr, "step.exception_recorded", reasoning=task.reason)
            self._finish(s, run, wf, step, sr, {"exception": who}, human_touched=True, lenient=True)
        elif option == "defer" and spec.defer:
            act = self._activation(run, self.deps.clock())
            payload = {k: cel.evaluate_py(e, act) for k, e in spec.defer.payload.items()}
            child, _ = self._start_run_in(
                s, spec.defer.workflow, {**payload, "reason": task.reason}, actor=f"run:{run.id}",
                subject_id=run.subject_id, parent_run_id=run.id,
            )  # fmt: skip
            deferred = {"deferred": {**who, "run_id": str(child)}}
            self._finish(s, run, wf, step, sr, deferred, human_touched=True, lenient=True)
        elif option == "override" and spec.override == "rerun":
            fields = list((task.context_packet or {}).get("fields") or [])
            sr.input = {"accepted": {**output, **who, "fields": fields}}
            sr.error, sr.attempt = None, 0
            self._set_status(s, wf, run, sr, m.StepStatus.READY)
            self._advance(s, run, wf)
        else:
            return False
        return True

    def _send_back(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        to: str,
        note: Mapping[str, Any],
    ) -> None:
        """Repeat the steps from `to` up to `step`. What they did before stays in the audit log."""
        again = steps_between(wf, to, step.id)
        rows = list(
            s.scalars(
                select(m.StepRun)
                .where(m.StepRun.run_id == run.id, m.StepRun.step_id.in_(again))
                .with_for_update()
            )
        )
        if any(sr.status is m.StepStatus.RUNNING for sr in rows):
            raise TaskDecisionRefused("a step is running right now; try again in a moment")
        run.context = {**run.context, "ctx": {**run.context.get("ctx", {}), **dict(note)}}
        self._audit(s, wf, run, None, "run.sent_back", data={"to": to, "steps": again})
        ids = [sr.id for sr in rows]
        s.flush()
        s.execute(
            update(m.HumanTask)
            .where(m.HumanTask.step_run_id.in_(ids), m.HumanTask.status.in_(OPEN_TASK))
            .values(status=m.HumanTaskStatus.CANCELLED)
        )
        s.execute(
            update(m.Timer)
            .where(m.Timer.step_run_id.in_(ids), m.Timer.fired_at.is_(None))
            .values(fired_at=self.deps.clock())
        )
        for sr in rows:
            sr.round += 1
            sr.attempt = 0
            sr.input = sr.output = sr.error = None
            sr.started_at = sr.finished_at = sr.next_attempt_at = None
            self._set_status(s, wf, run, sr, m.StepStatus.PENDING, data={"round": sr.round})
        s.flush()
        self._advance(s, run, wf)

    @staticmethod
    def _close_escalations(s: Session, sr: m.StepRun) -> None:
        """The task has been decided, so its overdue notices have nothing left to say."""
        s.execute(
            update(m.HumanTask)
            .where(
                m.HumanTask.step_run_id == sr.id,
                m.HumanTask.action == ESCALATION_ACTION,
                m.HumanTask.status.in_(OPEN_TASK),
            )
            .values(status=m.HumanTaskStatus.CANCELLED)
        )

    def _open_follow_up(
        self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition, sr: m.StepRun | None
    ) -> None:
        """A run stopped for good: someone still has to tell people and deal with what was set up."""
        rows = s.scalars(
            select(m.StepRun)
            .where(
                m.StepRun.run_id == run.id,
                m.StepRun.kind == m.StepKind.CONNECTOR,
                m.StepRun.status == m.StepStatus.SUCCEEDED,
            )
            .order_by(m.StepRun.finished_at)
        )
        done = [r.step_id for r in rows if "exception" not in (r.output or {})]
        if sr is None:
            sr = s.scalars(
                select(m.StepRun).where(m.StepRun.run_id == run.id).order_by(m.StepRun.created_at)
            ).first()
        now = self.deps.clock()
        cfg = get_config().app.sla_defaults
        task = m.HumanTask(
            run_id=run.id,
            step_run_id=sr.id if sr else None,
            kind=m.HumanTaskKind.EXCEPTION,
            action=FOLLOW_UP_ACTION,
            assignee_role=cfg.escalate_to,
            options=(["restart"] if run.business_key else []) + ["close"],
            sla_due_at=now + parse_duration(cfg.escalate_after),
            context_packet={
                "step": sr.step_id if sr else None,
                "workflow": f"{wf.name}@{wf.version}",
                "reason": str(((sr.error if sr else None) or {}).get("reason") or run.status.value),
                "already_done": done,
            },
        )
        s.add(task)
        s.flush()
        self._audit(s, wf, run, None, "run.follow_up_opened", data={"task_id": str(task.id)})

    def _restart(self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition, actor: str) -> None:
        """Start the work again for the same business event. Steps marked `once: business` find
        what the stopped run already set up."""
        trigger = dict(run.context.get("trigger", {}))
        try:
            new_id, created = self._start_run_in(
                s, wf.name, trigger, actor=actor, subject_id=run.subject_id, parent_run_id=run.id
            )
        except TriggerRefused as exc:
            raise TaskDecisionRefused(str(exc)) from None
        self._audit(s, wf, run, None, "run.restarted",
                    data={"new_run_id": str(new_id), "created": created})  # fmt: skip

    def _apply_escalation(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        option: str,
        output: dict[str, Any],
        user_id: uuid.UUID,
    ) -> None:
        """An SLA escalation: chase leaves the step waiting, override completes it, fail fails it."""
        if option in ("ask_again", "record_exception"):
            task = s.scalars(
                select(m.HumanTask)
                .where(m.HumanTask.step_run_id == sr.id, m.HumanTask.action == ESCALATION_ACTION)
                .order_by(m.HumanTask.decided_at.desc().nulls_last())
            ).first()
            assert task is not None
            self._apply_recovery(s, run, wf, step, sr, task, option, output, user_id)
        elif option == "chase":
            now = self.deps.clock()
            # Chase whoever the step waits on: the role that has to decide it, else the subject.
            waiting_on = s.scalar(
                select(m.HumanTask.assignee_role)
                .where(
                    m.HumanTask.step_run_id == sr.id,
                    m.HumanTask.status.in_(OPEN_TASK),
                    m.HumanTask.kind.in_(DECISION_TASKS),
                )
                .limit(1)
            )
            self.deps.notifier.notify(
                waiting_on or "subject", "chase", {"run_id": str(run.id), "step": step.id}
            )
            if step.sla is not None and step.sla.escalate_delay is not None:
                s.add(
                    m.Timer(
                        step_run_id=sr.id,
                        due_at=now + step.sla.escalate_delay,
                        purpose=m.TimerPurpose.SLA_ESCALATE,
                        payload={"to": step.sla.escalate_to},
                    )
                )
            else:
                late = s.scalar(
                    select(m.HumanTask)
                    .where(
                        m.HumanTask.step_run_id == sr.id,
                        m.HumanTask.action != ESCALATION_ACTION,
                        m.HumanTask.status.in_(OPEN_TASK),
                    )
                    .limit(1)
                )
                if late is not None:
                    self._arm_deadline(s, sr, step, late, now)
            self._audit(s, wf, run, sr, "sla.chased", data={"by": str(user_id)})
        elif option == "override":
            self._override(s, run, wf, step, sr, output, user_id)
        elif option == "fail":
            self._fail_step(s, run, wf, sr)
        else:
            raise TaskDecisionRefused(f"no handler for option {option!r}")

    def _awaits_approver(self, s: Session, step: Step, sr: m.StepRun) -> bool:
        """True if the step's action is reserved and its approver has not decided it yet."""
        if self.policy.policies(s).reserved_approver(step.action) is None:
            return False
        latest = s.scalar(
            select(m.HumanTask.status)
            .where(
                m.HumanTask.step_run_id == sr.id,
                m.HumanTask.kind == m.HumanTaskKind.RESERVED_DECISION,
            )
            .order_by(m.HumanTask.created_at.desc())
            .limit(1)
        )
        return latest is not m.HumanTaskStatus.DECIDED

    def _offered(self, s: Session, step: Step, sr: m.StepRun, options: Sequence[str]) -> list[str]:
        """`options`, without `override` where that would skip a reserved decision (PRD 6.3)."""
        if list(options) == ESCALATION_OPTIONS and step.problem is not None:
            # The workflow says how this step recovers, so an overdue one recovers the same way.
            known = {"ask_again", "record_exception"}
            options = ["chase", *(o for o in step.problem.options if o in known), "fail"]
        if "override" in options and self._awaits_approver(s, step, sr):
            return [o for o in options if o != "override"]
        return list(options)

    def _override(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        step: Step,
        sr: m.StepRun,
        output: dict[str, Any],
        user_id: uuid.UUID,
    ) -> None:
        if self._awaits_approver(s, step, sr):
            # Checked here too: a task opened before the action was reserved still offers it.
            role = self.policy.policies(s).reserved_approver(step.action)
            raise TaskDecisionRefused(f"{step.action} is a reserved decision for {role}")
        if step.kind == "connector" and step.uses:
            # Relay will not perform this side effect; close the row so it is not left pending.
            ledger.abandon(
                s,
                ledger.step_key(run, step, sr.round),
                self.deps.clock(),
                note={"override_by": str(user_id)},
            )
        sr.input = {**(sr.input or {}), "overridden": str(user_id)}
        self._finish(s, run, wf, step, sr, output, human_touched=True, extra={"override": True})

    def _fail_step(
        self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition, sr: m.StepRun
    ) -> None:
        sr.lease_owner = None
        self._set_status(s, wf, run, sr, m.StepStatus.FAILED)
        self._advance(s, run, wf)

    def record_subject_action(
        self,
        run_id: uuid.UUID,
        action: str,
        payload: Mapping[str, Any] | None = None,
        *,
        actor: str,
    ) -> bool:
        """The data subject did `action` (uploaded documents, acknowledged policies, ...).
        Not a human touch: counted in `subject_actions`. Returns False if nothing was waiting."""
        with self.sessions.begin() as s:
            run = s.get(m.WorkflowRun, run_id, with_for_update=True)
            if run is None:
                return False
            wf = self.definitions.get(s, run.definition_name, run.definition_version)
            for sr in s.scalars(
                select(m.StepRun).where(
                    m.StepRun.run_id == run_id, m.StepRun.status == m.StepStatus.WAITING_TIMER
                )
            ):
                step = wf.step(sr.step_id)
                if step.for_subject_action == action:
                    sr.subject_actions += 1
                    self._audit(
                        s, wf, run, sr, "subject.action", data={"action": action, "actor": actor}
                    )
                    self._finish(s, run, wf, step, sr, dict(payload or {}))
                    return True
        return False

    def cancel_run(self, run_id: uuid.UUID, *, actor: str, reason: str) -> None:
        """Cancel a run: open tasks are cancelled, non-terminal steps stop."""
        with self.sessions.begin() as s:
            run = s.get(m.WorkflowRun, run_id, with_for_update=True)
            if run is None or run.status in (
                m.RunStatus.COMPLETED,
                m.RunStatus.FAILED,
                m.RunStatus.CANCELLED,
            ):
                return
            wf = self._cancel_in(s, run, actor=actor, reason=reason)
            touched = s.scalar(
                select(func.count())
                .select_from(m.StepRun)
                .where(
                    m.StepRun.run_id == run.id,
                    m.StepRun.kind == m.StepKind.CONNECTOR,
                    m.StepRun.status == m.StepStatus.SUCCEEDED,
                )
            )
            if touched:  # something outside Relay may have to be undone
                self._open_follow_up(s, run, wf, None)

    def _cancel_in(
        self, s: Session, run: m.WorkflowRun, *, actor: str, reason: str
    ) -> WorkflowDefinition:
        wf = self.definitions.get(s, run.definition_name, run.definition_version)
        run.status = m.RunStatus.CANCELLED
        run.completed_at = self.deps.clock()
        self._stop_remaining(s, run, wf, "run cancelled")
        self._audit(s, wf, run, None, "run.cancelled", data={"actor": actor}, reasoning=reason)
        return wf

    def _close_obsolete(self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition) -> None:
        """Cancel this employee's other runs that make no sense now that this one is complete."""
        if run.employee_id is None:
            return
        for rule in wf.closes:
            for other in s.scalars(
                select(m.WorkflowRun)
                .where(
                    m.WorkflowRun.employee_id == run.employee_id,
                    m.WorkflowRun.definition_name == rule.workflow,
                    m.WorkflowRun.status.not_in(RUN_ENDED),
                    m.WorkflowRun.id != run.id,
                )
                .with_for_update()
            ):
                self._cancel_in(s, other, actor=f"run:{run.id}", reason=rule.reason)

    def _stop_remaining(
        self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition, reason: str
    ) -> None:
        """The run has ended: skip every step that has not finished and close its open tasks.

        A RUNNING step is left alone: its worker is mid-call, and `_execute_inner` / `_relock`
        record the truthful outcome. Steps leased later see the ended run and skip themselves.
        """
        for sr in s.scalars(select(m.StepRun).where(m.StepRun.run_id == run.id).with_for_update()):
            if sr.status in TERMINAL or sr.status is m.StepStatus.RUNNING:
                continue
            self._set_status(s, wf, run, sr, m.StepStatus.SKIPPED, data={"reason": reason})
        s.execute(
            update(m.HumanTask)
            .where(m.HumanTask.run_id == run.id, m.HumanTask.status.in_(OPEN_TASK))
            .values(status=m.HumanTaskStatus.CANCELLED)
        )

    # ================================================================ timers and SLAs

    def _arm_sla(self, s: Session, sr: m.StepRun, step: Step, now: datetime) -> None:
        if step.sla is None:
            return
        for d in step.sla.remind_at:
            s.add(
                m.Timer(
                    step_run_id=sr.id,
                    due_at=now + parse_duration(d),
                    purpose=m.TimerPurpose.SLA_REMINDER,
                    payload={"after": d},
                )
            )
        esc = step.sla.escalate_delay
        if esc is not None:
            s.add(
                m.Timer(
                    step_run_id=sr.id,
                    due_at=now + esc,
                    purpose=m.TimerPurpose.SLA_ESCALATE,
                    payload={"to": step.sla.escalate_to},
                )
            )

    def _fire_timers(self) -> int:
        now = self.deps.clock()
        fired = 0
        with self.sessions.begin() as s:
            timers = list(
                s.scalars(
                    select(m.Timer)
                    .where(m.Timer.fired_at.is_(None), m.Timer.due_at <= now)
                    .order_by(m.Timer.due_at)
                    .limit(50)
                    .with_for_update(skip_locked=True)
                )
            )
            for t in timers:
                t.fired_at = now
                fired += 1
                sr = s.get(m.StepRun, t.step_run_id, with_for_update=True)
                if sr is None or sr.status in TERMINAL:
                    continue
                run = s.get(m.WorkflowRun, sr.run_id, with_for_update=True)
                assert run is not None
                about = (t.payload or {}).get("task")
                if about is not None:
                    watched = s.get(m.HumanTask, uuid.UUID(about))
                    if watched is None or watched.status not in OPEN_TASK:
                        continue  # decided in time
                wf = self.definitions.get(s, run.definition_name, run.definition_version)
                step = wf.step(sr.step_id)
                if t.purpose is m.TimerPurpose.WAIT and sr.status is m.StepStatus.WAITING_TIMER:
                    self._finish(s, run, wf, step, sr, {"waited_until": t.due_at.isoformat()})
                elif t.purpose is m.TimerPurpose.SLA_REMINDER:
                    team = (t.payload or {}).get("team") or (
                        step.sla.escalate_to if step.sla and step.sla.escalate_to else "hr_ops"
                    )
                    self.deps.notifier.notify(
                        team,
                        "sla_reminder",
                        {
                            "run_id": str(run.id),
                            "step": step.id,
                            "after": (t.payload or {}).get("after"),
                        },
                    )
                    sla = dict(run.context.get("sla", {}))
                    sla["reminders"] = int(sla.get("reminders", 0)) + 1
                    run.context = {**run.context, "sla": sla}
                    self._audit(s, wf, run, sr, "sla.reminder", data={"team": team})
                elif t.purpose is m.TimerPurpose.SLA_ESCALATE:
                    role = (t.payload or {}).get("to") or "hr_ops"
                    s.add(
                        m.HumanTask(
                            run_id=run.id,
                            step_run_id=sr.id,
                            kind=m.HumanTaskKind.EXCEPTION,
                            action=ESCALATION_ACTION,
                            assignee_role=role,
                            # A late decision is still that person's to make: HR can only chase.
                            options=["chase"]
                            if about is not None
                            else self._offered(s, step, sr, ESCALATION_OPTIONS),
                            context_packet={
                                "step": step.id,
                                "workflow": f"{wf.name}@{wf.version}",
                                "reason": "SLA exceeded",
                            },
                            sla_due_at=now
                            + parse_duration(get_config().app.sla_defaults.escalate_after),
                        )
                    )
                    self.deps.notifier.notify(
                        role, "sla_escalation", {"run_id": str(run.id), "step": step.id}
                    )
                    self._audit(s, wf, run, sr, "sla.escalated", data={"to": role})
        return fired

    # ================================================================ state

    def _set_status(
        self,
        s: Session,
        wf: WorkflowDefinition,
        run: m.WorkflowRun,
        sr: m.StepRun,
        status: m.StepStatus,
        *,
        decision: Decision | None = None,
        data: Mapping[str, Any] | None = None,
    ) -> None:
        sr.status = status
        if status in TERMINAL:
            if sr.finished_at is None:
                sr.finished_at = self.deps.clock()
            s.flush()  # a task decided in this transaction must be DECIDED before the update
            s.execute(
                update(m.HumanTask)
                .where(m.HumanTask.step_run_id == sr.id, m.HumanTask.status.in_(OPEN_TASK))
                .values(status=m.HumanTaskStatus.CANCELLED)
            )
        self._audit(
            s, wf, run, sr, f"step.{status.value.lower()}", decision=decision, data=dict(data or {})
        )

    def _advance(self, s: Session, run: m.WorkflowRun, wf: WorkflowDefinition) -> None:
        """Promote PENDING steps whose needs are met; complete or fail the run."""
        # `key_share`: workers still take turns, but someone adding a record about the run (a new
        # link for the joiner) is not blocked, so the two cannot wait for each other for ever.
        s.execute(
            select(m.WorkflowRun.id)
            .where(m.WorkflowRun.id == run.id)
            .with_for_update(key_share=True)
        )
        if run.status in (m.RunStatus.CANCELLED, m.RunStatus.COMPLETED, m.RunStatus.FAILED):
            return
        now = self.deps.clock()
        rows = {
            sr.step_id: sr for sr in s.scalars(select(m.StepRun).where(m.StepRun.run_id == run.id))
        }
        changed = True
        while changed:
            changed = False
            for step in wf.flat_steps():
                sr = rows[step.id]
                if sr.status is not m.StepStatus.PENDING:
                    continue
                if not all(rows[n].status in TERMINAL_OK for n in step.needs):
                    continue
                if step.when and not cel.evaluate_bool(step.when, self._activation(run, now)):
                    sr.finished_at = now
                    self._set_status(s, wf, run, sr, m.StepStatus.SKIPPED)
                else:
                    self._set_status(s, wf, run, sr, m.StepStatus.READY)
                    if step.kind == "wait" and step.for_subject_action:
                        sr.started_at = now  # subject wait window starts (excluded from cycle time)
                    self._arm_sla(s, sr, step, now)
                changed = True
        statuses = {sr.status for sr in rows.values()}
        if m.StepStatus.FAILED in statuses:
            run.status = m.RunStatus.FAILED
            run.completed_at = now
            self._stop_remaining(s, run, wf, "run failed")
            self._audit(s, wf, run, None, "run.failed")
            failed = next(r for r in rows.values() if r.status is m.StepStatus.FAILED)
            self._open_follow_up(s, run, wf, failed)
        elif statuses <= TERMINAL_OK and self._hold_for_outcomes(s, run, wf, rows):
            pass  # each missing result now has a task, and the run waits for it
        elif statuses <= TERMINAL_OK:
            run.status = m.RunStatus.COMPLETED
            run.completed_at = now
            cfg = get_config()
            allocate_infra(s, run.id, cfg.infra_costs, cfg.volumes)
            self._audit(s, wf, run, None, "run.completed")
            act = self._activation(run, now)
            self._close_obsolete(s, run, wf)
            for child in wf.on_complete:
                if child.when and not cel.evaluate_bool(child.when, act):
                    continue
                payload = {k: cel.evaluate_py(expr, act) for k, expr in child.payload.items()}
                child_id, _ = self._start_run_in(
                    s, child.workflow, payload, actor=f"run:{run.id}", subject_id=run.subject_id,
                    parent_run_id=run.id,
                )  # fmt: skip
                self._audit(s, wf, run, None, "run.child_started",
                            data={"workflow": child.workflow, "child_run_id": str(child_id)})  # fmt: skip
        elif statuses & {m.StepStatus.READY, m.StepStatus.RUNNING, m.StepStatus.RETRY_SCHEDULED}:
            if run.status is not m.RunStatus.PAUSED or m.StepStatus.PAUSED not in statuses:
                run.status = m.RunStatus.RUNNING
        elif m.StepStatus.PAUSED in statuses:
            run.status = m.RunStatus.PAUSED
        else:
            run.status = m.RunStatus.WAITING

    def _hold_for_outcomes(
        self,
        s: Session,
        run: m.WorkflowRun,
        wf: WorkflowDefinition,
        rows: Mapping[str, m.StepRun],
    ) -> bool:
        """Every step is done. If a promised result is missing, open a task for it instead of
        completing. Returns True if the run has to wait."""
        missing = unmet(wf, rows, self._activation(run, self.deps.clock()))
        for status in missing:
            sr = rows[status.outcome.step]
            sr.finished_at = None
            sr.error = {"type": OutcomeMissing.__name__, "reason": status.note}
            self._audit(s, wf, run, sr, "outcome.missing", data={"outcome": status.outcome.id})
            self._open_problem(
                s, run, wf, wf.step(sr.step_id), sr, kind=m.HumanTaskKind.EXCEPTION,
                packet={"reason": f"Not confirmed: {status.outcome.title}. {status.note}"},
            )  # fmt: skip
        return bool(missing)

    # ================================================================ helpers

    def _activation(self, run: m.WorkflowRun, now: datetime) -> dict[str, Any]:
        return {
            "ctx": run.context.get("ctx", {}),
            "trigger": run.context.get("trigger", {}),
            "now": now.isoformat(),
            "run_id": str(run.id),
        }

    def _eval_map(
        self,
        exprs: Mapping[str, str],
        run: m.WorkflowRun,
        now: datetime,
        extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        act = {**self._activation(run, now), **dict(extra or {})}
        return {k: cel.evaluate_py(e, act) for k, e in exprs.items()}

    def _audit(
        self,
        s: Session,
        wf: WorkflowDefinition,
        run: m.WorkflowRun,
        sr: m.StepRun | None,
        action: str,
        *,
        actor: Actor | None = None,
        effect: str | None = None,
        decision: Decision | None = None,
        data: Mapping[str, Any] | None = None,
        reasoning: str | None = None,
    ) -> None:
        who = actor or ENGINE_ACTOR
        details = {**({"step": sr.step_id} if sr else {}), **dict(data or {})}
        stamp = {field: details.pop(field, None) for field in STAMP_FIELDS}
        append_event(
            s,
            AuditEntry(
                actor_type=m.ActorType(who.type),
                actor_id=who.id,
                on_behalf_of=DEFAULT_POOL if who.type != "human" else None,
                action=action,
                subject_type=run.subject_type,
                subject_id=run.subject_id,
                run_id=run.id,
                step_run_id=sr.id if sr else None,
                effect=effect or (decision.effect if decision else None),
                workflow_def_version=f"{wf.name}@{wf.version}",
                policy_version=decision.policy_version if decision else None,
                reasoning=reasoning or (decision.reason if decision else None),
                data=details,
                **stamp,
            ),
        )
