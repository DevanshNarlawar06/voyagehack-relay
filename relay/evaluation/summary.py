"""Totals over stored evaluations, and who may still have to look at one."""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.config import EvaluationConfig
from relay.db import models as m

PROBLEMS = frozenset({"fail", "incomplete", "unable_to_verify"})


class EvaluationTotals(BaseModel):
    """`failed_checks` counts runs per failed check."""

    evaluated: int = 0
    passed: int = 0
    needs_review: int = 0
    awaiting_review: int = 0
    problems_found: int = 0
    failed_checks: dict[str, int] = {}
    results: dict[str, int] = {}  # runs per business result, such as `verified`


class EvaluationSummary(EvaluationTotals):
    """All finished runs together, then each workflow."""

    by_workflow: dict[str, EvaluationTotals]
    ai_sample_percent: float


def awaiting_review(row: m.RunEvaluation) -> bool:
    """True while a person still has to look: a check failed, or the run is in the AI sample."""
    flagged = row.verdict is m.EvaluationVerdict.NEEDS_REVIEW or row.sampled
    return flagged and row.review_outcome is None


def _totals(rows: list[m.RunEvaluation]) -> EvaluationTotals:
    failed = Counter(c["check"] for row in rows for c in row.checks if c["result"] in PROBLEMS)
    needs_review = sum(row.verdict is m.EvaluationVerdict.NEEDS_REVIEW for row in rows)
    return EvaluationTotals(
        evaluated=len(rows),
        passed=len(rows) - needs_review,
        needs_review=needs_review,
        awaiting_review=sum(awaiting_review(row) for row in rows),
        problems_found=sum(row.review_outcome is m.ReviewOutcome.PROBLEM_FOUND for row in rows),
        failed_checks=dict(failed),
        results=dict(Counter(row.outcome for row in rows if row.outcome)),
    )


def summarize(session: Session, settings: EvaluationConfig) -> EvaluationSummary:
    """Count every stored evaluation, in total and by workflow."""
    by_workflow: dict[str, list[m.RunEvaluation]] = {}
    for row, workflow in session.execute(
        select(m.RunEvaluation, m.WorkflowRun.definition_name)
        .join(m.WorkflowRun, m.WorkflowRun.id == m.RunEvaluation.run_id)
        .order_by(m.WorkflowRun.definition_name)
    ):
        by_workflow.setdefault(workflow, []).append(row)
    everything = _totals([row for rows in by_workflow.values() for row in rows])
    return EvaluationSummary(
        **everything.model_dump(),
        by_workflow={name: _totals(rows) for name, rows in by_workflow.items()},
        ai_sample_percent=settings.ai_sample_percent,
    )
