"""Idempotency ledger for exactly-once side effects (PRD 11.5).

Protocol for every connector op with `side_effect: true`:
1. `key = sha256(f"{run_id}:{step_id}:{operation}")`, deliberately not attempt-scoped (see
   `step_key` for steps that happen once per business event).
2. `claim()` inserts the row as `pending` and COMMITS before the external call, so a crash after
   the call is visible to whoever retries. An existing row is returned as is.
3. The caller passes `key` as `Idempotency-Key` / `client_reference`.
4. `complete()` marks the row succeeded in the same transaction that marks the step SUCCEEDED.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relay.core.dsl.model import Step
from relay.db.models import IdempotencyLedger, LedgerStatus, WorkflowRun


def idempotency_key(run_id: UUID, step_id: str, operation: str) -> str:
    """The ledger key for one side effect of one step of one run."""
    return hashlib.sha256(f"{run_id}:{step_id}:{operation}".encode()).hexdigest()


def step_key(run: WorkflowRun, step: Step, step_round: int = 0) -> str:
    """The ledger key for a connector step.

    Normally one per run. A step marked `once: business` has one per business event, so a run
    started again for the same offer finds the laptop the first one ordered. A step that only
    sends something gets a new key each time a person sends the run back to it.
    """
    operation = step.uses or ""
    if step.once == "business" and run.business_key:
        scope = f"{run.definition_name}:{run.business_key}"
        return hashlib.sha256(f"{scope}:{step.id}:{operation}".encode()).hexdigest()
    if step_round:
        operation = f"{operation}:round-{step_round}"
    return idempotency_key(run.id, step.id, operation)


def request_hash(payload: dict[str, Any]) -> str:
    """Hash of the request body, to notice a changed payload under the same key."""
    blob = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    key: str
    status: LedgerStatus
    external_id: str | None
    response: dict[str, Any] | None
    fresh: bool  # True if this claim created the row


def claim(
    session: Session, key: str, connector: str, operation: str, payload: dict[str, Any]
) -> LedgerEntry:
    """Insert a pending row (or read the existing one). The caller must commit before calling out."""
    inserted = session.execute(
        insert(IdempotencyLedger)
        .values(
            key=key,
            connector=connector,
            operation=operation,
            request_hash=request_hash(payload),
            status=LedgerStatus.PENDING,
        )
        .on_conflict_do_nothing(index_elements=[IdempotencyLedger.key])
        .returning(IdempotencyLedger.id)
    ).first()
    row = session.scalar(select(IdempotencyLedger).where(IdempotencyLedger.key == key))
    assert row is not None
    return LedgerEntry(key, row.status, row.external_id, row.response, inserted is not None)


def complete(
    session: Session,
    key: str,
    *,
    external_id: str | None,
    response: dict[str, Any],
    at: datetime,
) -> None:
    """Mark the side effect done (same transaction as the step's SUCCEEDED)."""
    row = session.scalar(
        select(IdempotencyLedger).where(IdempotencyLedger.key == key).with_for_update()
    )
    assert row is not None
    row.status = LedgerStatus.SUCCEEDED
    row.external_id = external_id
    row.response = response
    row.completed_at = at


def fail_permanently(session: Session, key: str, at: datetime) -> None:
    """Record that the side effect will not happen (permanent error)."""
    row = session.scalar(select(IdempotencyLedger).where(IdempotencyLedger.key == key))
    if row is not None and row.status is LedgerStatus.PENDING:
        row.status = LedgerStatus.FAILED_PERMANENT
        row.completed_at = at


def reopen(session: Session, key: str, *, unconfirmed: bool = False) -> None:
    """A person fixed the data and chose retry: a permanently failed side effect may run again.

    The row goes back to `pending`, so the next attempt reconciles first and then calls out.
    `unconfirmed` also reopens one that was accepted but whose result could not be confirmed.
    """
    row = session.scalar(
        select(IdempotencyLedger).where(IdempotencyLedger.key == key).with_for_update()
    )
    reopened = {LedgerStatus.FAILED_PERMANENT} | (
        {LedgerStatus.SUCCEEDED} if unconfirmed else set()
    )
    if row is not None and row.status in reopened:
        row.status = LedgerStatus.PENDING
        row.completed_at = None


def abandon(session: Session, key: str, at: datetime, *, note: dict[str, Any]) -> None:
    """A person overrode the step: Relay will not perform this side effect. Closes a pending row."""
    row = session.scalar(
        select(IdempotencyLedger).where(IdempotencyLedger.key == key).with_for_update()
    )
    if row is not None and row.status is LedgerStatus.PENDING:
        row.status = LedgerStatus.FAILED_PERMANENT
        row.response = {**(row.response or {}), **note}
        row.completed_at = at
