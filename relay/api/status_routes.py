"""One public answer to "is Relay working?", for uptime monitors and a status page.

It says which part is in trouble and nothing else: no counts, names, addresses or error text.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from relay.api.deps import ApiServices, Db, Services
from relay.db import models as m

router = APIRouter(prefix="/api/v1", tags=["controls"])

# The worker looks for work every second, so a step left this long means nobody is picking it up.
WORKER_GRACE = timedelta(minutes=3)
# Anyone can call this, so the outside systems are asked at most this often.
SYSTEMS_CACHE_SECONDS = 30.0

State = Literal["ok", "problem", "unknown"]


class StatusOut(BaseModel):
    """`down`: nothing works. `degraded`: Relay is up, but one part is not."""

    status: Literal["ok", "degraded", "down"]
    checked_at: datetime
    database: State
    workflows: State
    connected_systems: State


def _workflows(session: Session, now: datetime) -> State:
    """Whether steps that could run are being picked up."""
    late = now - WORKER_GRACE
    stuck = session.scalar(
        select(m.StepRun.id)
        .where(
            or_(
                and_(m.StepRun.status == m.StepStatus.READY, m.StepRun.updated_at < late),
                and_(
                    m.StepRun.status == m.StepStatus.RETRY_SCHEDULED,
                    m.StepRun.next_attempt_at < late,
                ),
            )
        )
        .limit(1)
    )
    return "ok" if stuck is None else "problem"


async def _systems(request: Request, services: ApiServices) -> State:
    """Whether every connected system answers. Remembered for a short while."""
    known: tuple[float, State] | None = getattr(request.app.state, "systems_status", None)
    if known is not None and time.monotonic() - known[0] < SYSTEMS_CACHE_SECONDS:
        return known[1]
    found = await asyncio.gather(*(c.health() for c in services.connectors.values()))
    state: State = "ok" if all(h.healthy for h in found) else "problem"
    request.app.state.systems_status = (time.monotonic(), state)
    return state


@router.get("/status")
async def relay_status(
    request: Request, response: Response, session: Db, services: Services
) -> StatusOut:
    """Whether Relay and its parts are working. Public. 503 only when Relay itself is down."""
    now = services.clock()
    response.headers["Cache-Control"] = "no-store"
    try:
        workflows = await asyncio.to_thread(_workflows, session, now)
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return StatusOut(
            status="down",
            checked_at=now,
            database="problem",
            workflows="unknown",
            connected_systems="unknown",
        )
    systems = await _systems(request, services)
    return StatusOut(
        status="ok" if workflows == systems == "ok" else "degraded",
        checked_at=now,
        database="ok",
        workflows=workflows,
        connected_systems=systems,
    )
