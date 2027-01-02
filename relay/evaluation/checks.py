"""The seven checks on a finished run. Fixed rules only: the same run always gets the same result.

Everything here is pure: `RunFacts` in, `Evaluation` out. Reasons are kept after a person's data is
deleted, so they may name steps, counts and kinds of data, but never a value, a name or free text.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from relay.config import EvaluationConfig
from relay.core.policy.baseline import baseline_approver
from relay.db.models import (
    EvaluationVerdict,
    HumanTaskKind,
    LedgerStatus,
    RunStatus,
    StepKind,
    StepStatus,
)

# Raise this whenever a check changes. Stored results keep the version that produced them.
# 2: the business result is checked against the real systems, and an outside action needs a record.
EVALUATOR_VERSION = 2

CheckName = Literal[
    "outcome", "business_result", "rules", "ai_quality", "no_duplicates", "privacy", "time_and_cost"
]
CheckResult = Literal["pass", "fail", "incomplete", "unable_to_verify", "not_applicable"]
# What came of the run for the business. Finishing every step is not enough to be `verified`.
BusinessResult = Literal[
    "verified",
    "verified_with_exceptions",  # a person recorded why something was left out, or handed it on
    "not_achieved",
    "incomplete",
    "unable_to_verify",
    "not_applicable",
]

# What a person chose when they did not take the AI's answer.
_REJECTED = frozenset({"override", "retry", "fail"})


@dataclass(frozen=True, slots=True)
class StepFacts:
    """What is known about one step of the workflow version the run used."""

    step_id: str
    kind: StepKind
    action: str
    conditional: bool = False  # the workflow gives a condition for running it
    status: StepStatus | None = None  # None: the run has no record of this step
    decision_effect: str | None = None  # the last policy decision on it
    started_at: datetime | None = None
    finished_at: datetime | None = None
    ledger: LedgerStatus | None = None  # outside actions only
    changes_outside: bool = False  # it did something in another system, so there must be a record


@dataclass(frozen=True, slots=True)
class TaskFacts:
    """One task a person decided."""

    step_id: str | None
    kind: HumanTaskKind
    option: str | None
    by_person: bool
    had_ai_answer: bool = False  # the task showed an AI answer to accept or replace


@dataclass(frozen=True, slots=True)
class ResultFacts:
    """One result the workflow promises: what the run's record claims, and what was found when
    looking independently of it."""

    title: str
    claim: Literal["met", "missing", "not_expected", "exception", "deferred", "unknown"]
    found: Literal["holds", "differs", "unknown", "not_checked"] = "not_checked"
    why: str = ""  # a plain sentence, without any value about a person


@dataclass(frozen=True, slots=True)
class RunFacts:
    """Everything the checks read about one finished run."""

    run_id: uuid.UUID
    workflow: str
    status: RunStatus
    steps: tuple[StepFacts, ...]
    tasks: tuple[TaskFacts, ...] = ()
    reserved_actions: frozenset[str] = frozenset()  # what the policy reserved during the run
    results: tuple[ResultFacts, ...] = ()
    duplicated_steps: tuple[str, ...] = ()
    late_steps: tuple[str, ...] = ()  # went past their own time limit
    ai_messages: int = 0
    unmasked: tuple[tuple[str, int], ...] = field(default=())  # kind of data, messages with it
    variable_cost_inr: Decimal = Decimal(0)


class Check(BaseModel):
    """One check's result. `reasons` says why it failed, `note` what was looked at."""

    model_config = ConfigDict(frozen=True)

    check: CheckName
    result: CheckResult
    note: str
    reasons: list[str] = []


class Evaluation(BaseModel):
    """The result for one run."""

    model_config = ConfigDict(frozen=True)

    verdict: EvaluationVerdict
    checks: list[Check]
    outcome: BusinessResult
    sampled: bool


def _name(step_id: str) -> str:
    return step_id.replace("_", " ").capitalize()


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _check(name: CheckName, note: str, reasons: list[str]) -> Check:
    return Check(check=name, result="fail" if reasons else "pass", note=note, reasons=reasons)


def _outcome(run: RunFacts) -> Check:
    reasons = []
    if run.status is RunStatus.CANCELLED:
        reasons.append("The run was cancelled before it finished.")
    elif run.status is RunStatus.FAILED:
        reasons += [
            f"{_name(s.step_id)} failed." for s in run.steps if s.status is StepStatus.FAILED
        ] or ["The run failed."]
    else:
        for step in run.steps:
            if step.status is StepStatus.SKIPPED and not step.conditional:
                reasons.append(
                    f"{_name(step.step_id)} was skipped without a condition allowing it."
                )
            elif step.status not in (StepStatus.SUCCEEDED, StepStatus.SKIPPED):
                reasons.append(f"{_name(step.step_id)} did not finish.")
    done = sum(s.status is StepStatus.SUCCEEDED for s in run.steps)
    skipped = sum(s.status is StepStatus.SKIPPED for s in run.steps)
    note = f"{done} of {_count(len(run.steps), 'step')} finished, {skipped} not needed."
    if run.status is not RunStatus.COMPLETED:
        note = f"{done} of {_count(len(run.steps), 'step')} finished."
    return _check("outcome", note, reasons)


def _business_result(run: RunFacts) -> tuple[Check, BusinessResult]:
    """Whether the run achieved what it is for.

    What was found wins over what the run claims. A claim nobody could check is never a pass.
    """
    if not run.results:
        note = "This workflow does not say which results to check."
        return Check(check="business_result", result="not_applicable", note=note), "not_applicable"
    wrong: list[str] = []
    unfinished: list[str] = []
    unsure: list[str] = []
    excepted = 0
    expected = [r for r in run.results if not (r.claim == "not_expected" and r.found != "differs")]
    completed = run.status is RunStatus.COMPLETED
    for r in expected:
        detail = f" {r.why}" if r.why else ""
        if r.claim in ("exception", "deferred"):
            excepted += 1
        elif r.found == "differs" and (completed or r.claim == "met"):
            wrong.append(f"{r.title}: this is not the case.{detail}")
        elif r.claim == "missing" or r.found == "differs":
            (wrong if completed else unfinished).append(f"{r.title}: not done.{detail}")
        elif r.found == "unknown" or (r.claim == "unknown" and r.found == "not_checked"):
            unsure.append(f"{r.title}: could not be checked.{detail}")
    bad = len(wrong) + len(unfinished) + len(unsure)
    note = f"{len(expected) - bad - excepted} of {_count(len(expected), 'result')} confirmed."
    if excepted:
        note += f" {_count(excepted, 'exception')} recorded by a person."
    result: CheckResult = "pass"
    outcome: BusinessResult = "verified_with_exceptions" if excepted else "verified"
    if wrong:
        result, outcome = "fail", "not_achieved"
    elif unfinished or not completed:
        result, outcome = "incomplete", "incomplete"
    elif unsure:
        result, outcome = "unable_to_verify", "unable_to_verify"
    reasons = [*wrong, *unfinished, *unsure]
    return Check(check="business_result", result=result, note=note, reasons=reasons), outcome


def _rules(run: RunFacts) -> Check:
    reasons = []
    done = [s for s in run.steps if s.status is StepStatus.SUCCEEDED]
    reserved = 0
    decided = {
        t.step_id for t in run.tasks if t.kind is HumanTaskKind.RESERVED_DECISION and t.by_person
    }
    for step in done:
        if step.decision_effect is None:
            reasons.append(f"{_name(step.step_id)} has no policy decision on record.")
        elif step.decision_effect != "ALLOW":
            reasons.append(f"{_name(step.step_id)} went ahead without being allowed.")
        if step.action in run.reserved_actions or baseline_approver(step.action):
            reserved += 1
            if step.step_id not in decided:
                reasons.append(
                    f"{_name(step.step_id)} is a reserved decision, but no approver decided it."
                )
    note = f"{_count(len(done), 'step')} checked, {_count(reserved, 'reserved decision')}."
    return _check("rules", note, reasons)


def _ai_quality(run: RunFacts) -> Check:
    ai = [s for s in run.steps if s.kind is StepKind.SKILL and s.status is StepStatus.SUCCEEDED]
    rejected: dict[str, None] = {}  # ordered, one entry per step
    for task in run.tasks:
        if task.had_ai_answer and task.option in _REJECTED and task.step_id:
            rejected[task.step_id] = None
    if not ai and not rejected:
        return Check(check="ai_quality", result="not_applicable", note="No AI step ran.")
    return _check(
        "ai_quality",
        f"{_count(len(ai), 'AI step')} finished, {len(rejected)} corrected by a person.",
        [f"A person did not accept the AI's answer in {_name(s).lower()}." for s in rejected],
    )


def _no_duplicates(run: RunFacts) -> Check:
    recorded = [s for s in run.steps if s.ledger is not None]
    reasons = [f"{_name(s)} happened more than once outside Relay." for s in run.duplicated_steps]
    reasons += [
        f"It is not known whether {_name(s.step_id).lower()} happened outside Relay."
        for s in recorded
        if s.ledger is LedgerStatus.PENDING
    ]
    reasons += [
        f"There is no record that {_name(s.step_id).lower()} was done outside Relay."
        for s in run.steps
        if s.changes_outside and s.status is StepStatus.SUCCEEDED and s.ledger is None
    ]
    if not recorded and not reasons:
        return Check(
            check="no_duplicates",
            result="not_applicable",
            note="Nothing was changed outside Relay.",
        )
    done = sum(s.ledger is LedgerStatus.SUCCEEDED for s in recorded)
    return _check("no_duplicates", f"{_count(done, 'outside action')} recorded.", reasons)


def _privacy(run: RunFacts) -> Check:
    if not run.ai_messages:
        return Check(
            check="privacy", result="not_applicable", note="Nothing was sent to an AI model."
        )
    return _check(
        "privacy",
        f"{_count(run.ai_messages, 'message')} to the AI model checked.",
        [
            f"{kind} was not masked in {_count(messages, 'message')} to the AI model."
            for kind, messages in run.unmasked
        ],
    )


def working_time(steps: Iterable[StepFacts]) -> timedelta:
    """Time with at least one step open, leaving out steps that wait for a date or for a person
    outside HR. Steps open at the same time are counted once."""
    spans = sorted(
        (s.started_at, s.finished_at)
        for s in steps
        if s.kind is not StepKind.WAIT and s.started_at and s.finished_at
    )
    total, covered = timedelta(0), None
    for start, end in spans:
        begin = start if covered is None else max(start, covered)
        if end > begin:
            total += end - begin
            covered = end
    return total


def _time_and_cost(run: RunFacts, settings: EvaluationConfig) -> Check:
    target = settings.target_for(run.workflow)
    hours = working_time(run.steps) / timedelta(hours=1)
    reasons = [f"{_name(s)} went past its time limit." for s in run.late_steps]
    if hours > target.working_hours:
        reasons.append(f"Took {hours:.1f} working hours; the target is {target.working_hours:g}.")
    if run.variable_cost_inr > Decimal(str(target.variable_cost_inr)):
        reasons.append(
            f"Cost ₹{run.variable_cost_inr:.2f}; the target is ₹{target.variable_cost_inr:.2f}."
        )
    return _check(
        "time_and_cost", f"{hours:.1f} working hours, ₹{run.variable_cost_inr:.2f}.", reasons
    )


def _in_sample(run_id: uuid.UUID, percent: float) -> bool:
    """Whether a run is in the sample. Taken from its id, so it is repeatable and cannot be picked."""
    digest = hashlib.sha256(f"ai-sample:{run_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10_000 < percent * 100


def evaluate_run(run: RunFacts, settings: EvaluationConfig) -> Evaluation:
    """Run the seven checks. Anything that failed, is unfinished or could not be verified makes the
    verdict `needs_review`."""
    ai = _ai_quality(run)
    business, outcome = _business_result(run)
    checks = [
        _outcome(run),
        business,
        _rules(run),
        ai,
        _no_duplicates(run),
        _privacy(run),
        _time_and_cost(run, settings),
    ]
    failed = any(c.result not in ("pass", "not_applicable") for c in checks)
    # A person who settled a mismatch may have been correcting something the AI misread. The record
    # cannot tell, so a person looks at it.
    unclear = any(t.kind is HumanTaskKind.CONFLICT and t.option == "override" for t in run.tasks)
    sampled = (
        not failed
        and ai.result == "pass"
        and (unclear or _in_sample(run.run_id, settings.ai_sample_percent))
    )
    return Evaluation(
        verdict=EvaluationVerdict.NEEDS_REVIEW if failed else EvaluationVerdict.PASS,
        checks=checks,
        outcome=outcome,
        sampled=sampled,
    )
