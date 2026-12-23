"""Sample jobs and applicants for the demo company (`seed/hiring.yaml`). All fictional."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from relay.config import REPO_ROOT
from relay.core.engine.engine import Engine
from relay.db import models as m
from relay.hiring import service
from relay.hiring.scoring import Requirement

SEED_FILE = REPO_ROOT / "seed" / "hiring.yaml"
ACTOR = "system:seed"


def _manager(session: Session, email: str) -> m.User:
    user = session.scalar(select(m.User).where(m.User.email == email))
    if user is None:
        raise ValueError(f"No user {email}. Run `relay seed users` first.")
    return user


def load_hiring(engine: Engine, sessions: sessionmaker[Session], path: Path = SEED_FILE) -> int:
    """Create jobs and applications that are not there yet and start their runs. Idempotent."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    started = 0
    for spec in data["jobs"]:
        created: list[tuple[str, str]] = []
        with sessions.begin() as s:
            manager = _manager(s, spec["manager"])
            job = s.scalar(
                select(m.Job).where(m.Job.title == spec["title"], m.Job.created_by == ACTOR)
            ) or service.create_job(
                s,
                title=spec["title"],
                department=spec["department"],
                location=spec["location"],
                manager=manager,
                requirements=[Requirement.model_validate(r) for r in spec["requirements"]],
                created_by=ACTOR,
            )
            for person in spec["applicants"]:
                try:
                    row = service.create_application(
                        s,
                        job,
                        full_name=person["name"],
                        email=person["email"],
                        resume=person["resume"],
                        now=engine.deps.clock(),
                    )
                except service.HiringRefused:  # already loaded
                    continue
                created.append((row.ref, person["name"]))
        for ref, name in created:
            engine.handle_event(
                service.EVENT,
                {"application_ref": ref, "subject_label": name},
                actor=ACTOR,
                subject_id=ref,
            )
        started += len(created)
    return started
