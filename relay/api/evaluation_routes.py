"""Results of evaluating finished runs: one run, totals by workflow, and a person's review."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import Auth, Db, Services
from relay.api.views import about_one_of, subject_label, team_subject_ids
from relay.core.audit.writer import AuditEntry, append_event
from relay.db import models as m
from relay.evaluation.checks import BusinessResult, Check
from relay.evaluation.subject import person_of
from relay.evaluation.summary import PROBLEMS, EvaluationSummary, awaiting_review, summarize

router = APIRouter(prefix="/api/v1", tags=["evaluations"])

REVIEW = "runs.evaluation.review"


class EvaluationOut(BaseModel):
    """One run's result. `awaiting_review` is true until a person has looked at it."""

    run_id: UUID
    verdict: m.EvaluationVerdict
    checks: list[Check]
    outcome: BusinessResult | None  # None for a result from before this was checked
    sampled: bool
    awaiting_review: bool
    evaluated_at: datetime
    evaluator_version: int
    settings_version: int
    review_outcome: m.ReviewOutcome | None
    reviewed_by: str | None
    reviewed_at: datetime | None


class EvaluationRowOut(BaseModel):
    """A result in a list, with enough to open its run."""

    run_id: UUID
    definition_name: str
    subject_label: str
    verdict: m.EvaluationVerdict
    sampled: bool
    failed_checks: list[str]
    evaluated_at: datetime


class ReviewIn(BaseModel):
    """What the reviewer found. There is no free text, so nothing personal is kept."""

    outcome: m.ReviewOutcome


def _out(session: Session, row: m.RunEvaluation) -> EvaluationOut:
    reviewer = session.get(m.User, row.reviewed_by) if row.reviewed_by else None
    return EvaluationOut(
        run_id=row.run_id,
        verdict=row.verdict,
        checks=[Check.model_validate(c) for c in row.checks],
        outcome=cast("BusinessResult | None", row.outcome),
        sampled=row.sampled,
        awaiting_review=awaiting_review(row),
        evaluated_at=row.evaluated_at,
        evaluator_version=row.evaluator_version,
        settings_version=row.settings_version,
        review_outcome=row.review_outcome,
        reviewed_by=reviewer.display_name if reviewer else None,
        reviewed_at=row.reviewed_at,
    )


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} was not found.")


@router.get("/runs/{run_id}/evaluation")
def get_evaluation(run_id: UUID, auth: Auth, session: Db) -> EvaluationOut | None:
    """A run's result, or null while it has none. Managers see their own team's runs."""
    scope = None
    if auth.check("runs.read").effect != "ALLOW":
        auth.require("runs.read.team")
        scope = team_subject_ids(session, auth.user)
    run = session.get(m.WorkflowRun, run_id)
    if run is None or (scope is not None and not about_one_of(run, scope)):
        raise _not_found("This run")
    row = session.scalar(select(m.RunEvaluation).where(m.RunEvaluation.run_id == run_id))
    return _out(session, row) if row else None


@router.get("/evaluations/summary")
def evaluation_summary(auth: Auth, session: Db, services: Services) -> EvaluationSummary:
    """Totals for all finished runs and for each workflow."""
    auth.require("metrics.read")
    return summarize(session, services.config.evaluation)


@router.get("/evaluations/awaiting-review")
def list_awaiting_review(
    auth: Auth, session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[EvaluationRowOut]:
    """Results a person still has to look at, newest first."""
    auth.require("runs.read")
    rows = session.execute(
        select(m.RunEvaluation, m.WorkflowRun)
        .join(m.WorkflowRun, m.WorkflowRun.id == m.RunEvaluation.run_id)
        .where(
            m.RunEvaluation.review_outcome.is_(None),
            (m.RunEvaluation.verdict == m.EvaluationVerdict.NEEDS_REVIEW) | m.RunEvaluation.sampled,
        )
        .order_by(m.RunEvaluation.evaluated_at.desc(), m.RunEvaluation.id)
        .limit(limit)
    )
    return [
        EvaluationRowOut(
            run_id=run.id,
            definition_name=run.definition_name,
            subject_label=subject_label(run),
            verdict=row.verdict,
            sampled=row.sampled,
            failed_checks=[c["check"] for c in row.checks if c["result"] in PROBLEMS],
            evaluated_at=row.evaluated_at,
        )
        for row, run in rows
    ]


@router.post("/runs/{run_id}/evaluation/review")
def review_evaluation(
    run_id: UUID, body: ReviewIn, auth: Auth, session: Db, services: Services
) -> EvaluationOut:
    """Record what a person found. The result of the fixed checks stays as it was."""
    # Not tied to the run in the request: a stopped workflow must not block looking back at it.
    auth.require(REVIEW)
    row = session.scalar(
        select(m.RunEvaluation).where(m.RunEvaluation.run_id == run_id).with_for_update()
    )
    run = session.get(m.WorkflowRun, run_id)
    if row is None or run is None:
        raise _not_found("This run's evaluation")
    person = person_of(session, run)
    if person is not None and person.id == auth.user.person_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Someone else has to review your own run.")
    if not awaiting_review(row):
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is not waiting for a review.")
    row.review_outcome = body.outcome
    row.reviewed_by = auth.user.id
    row.reviewed_at = services.clock()
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action="run.evaluation.reviewed",
            subject_type=run.subject_type,
            subject_id=run.subject_id,
            run_id=run.id,
            data={"outcome": body.outcome.value, "evaluator_version": row.evaluator_version},
        ),
    )
    session.commit()
    return _out(session, row)
