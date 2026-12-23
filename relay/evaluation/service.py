"""Reads what a finished run left behind, evaluates it once and stores the result.

The worker calls `RunEvaluator` on every pass, so any workflow is covered, including ones
added or edited later. Steps are read from the version of the workflow that the run used.
"""

from __future__ import annotations

import enum
import logging
import re
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

import yaml
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from relay.config import EvaluationConfig
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.dsl.model import Step, parse_definition
from relay.core.ledger.ledger import idempotency_key
from relay.core.policy import ActionRequest, Actor, PolicyService, SubjectRef
from relay.db import models as m
from relay.evaluation.checks import (
    EVALUATOR_VERSION,
    RunFacts,
    StepFacts,
    TaskFacts,
    evaluate_run,
)
from relay.evaluation.subject import person_of
from relay.models.pii_gateway import PiiGateway

log = logging.getLogger(__name__)

EVALUATE = "runs.evaluate"
ACTOR = Actor(type="system", id="system:evaluator", roles=["system"])
_DENIED_PAUSE_SECONDS = 60
_ENDED = (m.RunStatus.COMPLETED, m.RunStatus.FAILED, m.RunStatus.CANCELLED)


class _Outcome(enum.Enum):
    STORED = enum.auto()
    NOTHING_TO_DO = enum.auto()
    DENIED = enum.auto()


def _steps(session: Session, run: m.WorkflowRun) -> dict[str, Step]:
    text = session.scalar(
        select(m.WorkflowDefinition.yaml).where(
            m.WorkflowDefinition.name == run.definition_name,
            m.WorkflowDefinition.version == run.definition_version,
        )
    )
    try:
        return {s.id: s for s in parse_definition(text).flat_steps()} if text else {}
    except (ValueError, yaml.YAMLError):
        return {}


def _unmasked(texts: list[str], name: str | None) -> tuple[tuple[str, int], ...]:
    """Kinds of personal data found in messages that should be masked, with how many had each."""
    gateway = PiiGateway()
    found: Counter[str] = Counter()
    pattern = re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE) if name else None
    for text in texts:
        kinds = {span.entity.value.replace("_", " ").capitalize() for span in gateway.analyze(text)}
        if pattern and pattern.search(text):
            kinds.add("The person's name")
        found.update(kinds)
    return tuple(sorted(found.items()))


def collect_facts(session: Session, run: m.WorkflowRun) -> RunFacts:
    """Read everything the checks need about one finished run."""
    defined = _steps(session, run)
    rows = {
        step.step_id: (step, effect)
        for step, effect in session.execute(
            select(m.StepRun, m.Decision.effect)
            .outerjoin(m.Decision, m.StepRun.decision_id == m.Decision.id)
            .where(m.StepRun.run_id == run.id)
        )
    }
    step_ids = {step.id: step_id for step_id, (step, _) in rows.items()}
    keys = {
        idempotency_key(run.id, s.id, s.uses): s.id
        for s in defined.values()
        if s.kind == "connector" and s.uses
    }
    ledger = {
        keys[key]: status
        for key, status in session.execute(
            select(m.IdempotencyLedger.key, m.IdempotencyLedger.status).where(
                m.IdempotencyLedger.key.in_(keys)
            )
        )
    }
    steps = []
    for step_id in dict.fromkeys([*defined, *rows]):
        spec = defined.get(step_id)
        row, effect = rows.get(step_id, (None, None))
        steps.append(
            StepFacts(
                step_id=step_id,
                kind=row.kind if row else m.StepKind(spec.kind if spec else "rule"),
                action=spec.action if spec else "",
                conditional=bool(spec and spec.when),
                status=row.status if row else None,
                decision_effect=effect.value if effect else None,
                started_at=row.started_at if row else None,
                finished_at=row.finished_at if row else None,
                ledger=ledger.get(step_id),
            )
        )
    tasks = session.scalars(
        select(m.HumanTask)
        .where(m.HumanTask.run_id == run.id, m.HumanTask.status == m.HumanTaskStatus.DECIDED)
        .order_by(m.HumanTask.created_at, m.HumanTask.id)
    )
    task_facts = tuple(
        TaskFacts(
            step_id=step_ids.get(t.step_run_id) if t.step_run_id else None,
            kind=t.kind,
            option=(t.decision or {}).get("option"),
            by_person=t.decided_by is not None,
            had_ai_answer=t.kind is m.HumanTaskKind.LOW_CONFIDENCE
            and "proposed" in (t.context_packet or {}),
        )
        for t in tasks
    )

    reserved: set[str] = set()
    duplicated: dict[str, None] = {}
    late: dict[str, None] = {}
    waits = {s.step_id for s in steps if s.kind is m.StepKind.WAIT}
    for event in session.scalars(
        select(m.AuditEvent).where(m.AuditEvent.run_id == run.id).order_by(m.AuditEvent.seq)
    ):
        at = step_ids.get(event.step_run_id) if event.step_run_id else None
        if event.action.startswith("policy.authorize:") and event.effect == "REQUIRE_HUMAN":
            if "reserved" in (event.data.get("rule_ids") or []):
                reserved.add(event.action.partition(":")[2])
        elif event.action == "connector.duplicates" and at:
            duplicated[at] = None
        elif event.action == "sla.escalated" and at and at not in waits:
            late[at] = None

    sent = list(
        session.scalars(
            select(m.ModelPayload.masked_text).where(
                m.ModelPayload.run_id == run.id,
                m.ModelPayload.direction == m.PayloadDirection.OUT,
            )
        )
    )
    person = person_of(session, run) if sent else None  # to search for the name, never stored
    cost = session.scalar(
        select(func.sum(m.CostEvent.cost_inr)).where(
            m.CostEvent.run_id == run.id, m.CostEvent.kind != m.CostKind.INFRA_ALLOC
        )
    )
    return RunFacts(
        run_id=run.id,
        workflow=run.definition_name,
        status=run.status,
        steps=tuple(steps),
        tasks=task_facts,
        reserved_actions=frozenset(reserved),
        duplicated_steps=tuple(duplicated),
        late_steps=tuple(late),
        ai_messages=len(sent),
        unmasked=_unmasked(sent, person.full_name if person else None),
        variable_cost_inr=cost or Decimal(0),
    )


class RunEvaluator:
    """Evaluates finished runs, each exactly once. One per worker process."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        policy: PolicyService,
        settings: EvaluationConfig,
        clock: Callable[[], datetime],
    ) -> None:
        """Bind the database, the policy engine, the targets and the engine's clock."""
        self._sessions = sessions
        self._policy = policy
        self._settings = settings
        self._clock = clock
        self._broken: set[uuid.UUID] = set()  # raised an error here: not tried again until restart
        self._quiet_until = float("-inf")

    def evaluate_pending(self, limit: int = 20) -> int:
        """Evaluate up to `limit` finished runs without a result. Returns how many it stored.

        Each run has its own transaction. A problem with one is logged and never stops the others
        or the worker.
        """
        if time.monotonic() < self._quiet_until:
            return 0
        stored = 0
        for run_id in self._pending(limit):
            try:
                with self._sessions.begin() as session:
                    outcome = self._evaluate(session, run_id)
            except Exception:
                log.exception("run %s could not be evaluated", run_id)
                self._broken.add(run_id)
                continue
            if outcome is _Outcome.DENIED:
                self._quiet_until = time.monotonic() + _DENIED_PAUSE_SECONDS
                break
            stored += outcome is _Outcome.STORED
        return stored

    def evaluate_all(self) -> int:
        """Evaluate every finished run that has no result yet, such as runs from before this."""
        total = 0
        while stored := self.evaluate_pending():
            total += stored
        return total

    def _pending(self, limit: int) -> list[uuid.UUID]:
        """Finished runs without a result, oldest first.

        A run with a step still in a worker's hands is left for later, and so is one whose workflow
        is switched off (PRD 6.9).
        """
        with self._sessions() as session:
            switches = self._policy.kill_switches(session).active
            stopped = {target for scope, target in switches if scope == "workflow"}
            if "*" in stopped or any(scope == "global" for scope, _ in switches):
                return []
            return list(
                session.scalars(
                    select(m.WorkflowRun.id)
                    .where(
                        m.WorkflowRun.status.in_(_ENDED),
                        m.WorkflowRun.definition_name.not_in(stopped),
                        m.WorkflowRun.id.not_in(self._broken),
                        ~exists().where(m.RunEvaluation.run_id == m.WorkflowRun.id),
                        ~exists().where(
                            m.StepRun.run_id == m.WorkflowRun.id,
                            m.StepRun.status == m.StepStatus.RUNNING,
                        ),
                    )
                    .order_by(m.WorkflowRun.completed_at, m.WorkflowRun.id)
                    .limit(limit)
                )
            )

    def _evaluate(self, session: Session, run_id: uuid.UUID) -> _Outcome:
        # The lock gives the run to one worker; a later one finds the result and stops.
        run = session.scalar(
            select(m.WorkflowRun)
            .where(m.WorkflowRun.id == run_id)
            .with_for_update(skip_locked=True)
        )
        if run is None or session.scalar(
            select(m.RunEvaluation.id).where(m.RunEvaluation.run_id == run_id)
        ):
            return _Outcome.NOTHING_TO_DO
        decision, _ = self._policy.authorize(
            session,
            ActionRequest(
                action=EVALUATE,
                actor=ACTOR,
                subject=SubjectRef(type=run.subject_type, id=run.subject_id),
                # In `resource`, not `run_id`: that field is for steps, and this belongs to no step.
                resource={"run_id": str(run.id)},
                workflow=run.definition_name,
            ),
        )
        if decision.effect != "ALLOW":
            log.warning("evaluation refused, pausing: %s", decision.reason)
            return _Outcome.DENIED
        result = evaluate_run(collect_facts(session, run), self._settings)
        versions = {
            "evaluator_version": EVALUATOR_VERSION,
            "settings_version": self._settings.version,
        }
        session.add(
            m.RunEvaluation(
                run_id=run.id,
                verdict=result.verdict,
                checks=[c.model_dump(mode="json") for c in result.checks],
                sampled=result.sampled,
                evaluated_at=self._clock(),
                **versions,
            )
        )
        append_event(
            session,
            AuditEntry(
                actor_type=m.ActorType.SYSTEM,
                actor_id=ACTOR.id,
                action="run.evaluated",
                subject_type=run.subject_type,
                subject_id=run.subject_id,
                run_id=run.id,
                workflow_def_version=f"{run.definition_name}@{run.definition_version}",
                policy_version=decision.policy_version,
                data={
                    "verdict": result.verdict.value,
                    "failed_checks": [c.check for c in result.checks if c.result == "fail"],
                    "sampled": result.sampled,
                    **versions,
                },
            ),
        )
        return _Outcome.STORED
