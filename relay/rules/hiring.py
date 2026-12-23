"""Hiring rules: open an application, add up the score, plan the interview, delete old data.

No AI here. The two skills in between see only what these rules hand on, and people decide.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from relay.core.engine.sealed import seal_value, unseal
from relay.core.errors import PermanentError
from relay.db import models as m
from relay.hiring.scoring import not_shown, score
from relay.hiring.text import hide_identity

INDIA = ZoneInfo("Asia/Kolkata")
NOTICE_WORKING_DAYS = 2
INTERVIEW_HOUR, INTERVIEW_MINUTES = 11, 45
DELETED = "Deleted applicant"
RETENTION_CATEGORY = "rejected_candidate_documents"
_ENDED = (m.RunStatus.COMPLETED, m.RunStatus.FAILED, m.RunStatus.CANCELLED)


class HiringRules:
    """Rule functions bound to the database and the active retention pack."""

    def __init__(
        self, sessions: sessionmaker[Session], categories: Callable[[], Mapping[str, Any]]
    ) -> None:
        """Bind the database and a reader for retention.yaml's categories."""
        self.sessions = sessions
        self.categories = categories

    def functions(self) -> dict[str, Callable[..., Mapping[str, Any]]]:
        """Name -> function, as workflows reference them in `uses`."""
        return {
            "rules.hiring.open_application": self.open_application,
            "rules.hiring.add_up_score": self.add_up_score,
            "rules.hiring.plan_interview": self.plan_interview,
            "rules.hiring.close_declined": self.close_declined,
            "rules.hiring.find_expired": self.find_expired,
            "rules.hiring.purge": self.purge,
        }

    @staticmethod
    def _application(s: Session, ref: str) -> m.Application:
        row = s.scalar(select(m.Application).where(m.Application.ref == ref).with_for_update())
        if row is None or row.resume_text is None:
            raise PermanentError(f"no application {ref} with a resume")
        return row

    def open_application(self, application_ref: str) -> dict[str, Any]:
        """What each later step needs, kept apart: contact details, the resume, the requirements."""
        with self.sessions.begin() as s:
            row = self._application(s, application_ref)
            job = s.get_one(m.Job, row.job_id)
            person = s.get_one(m.Person, row.person_id)
            manager = s.get_one(m.User, job.manager_user_id)
            consents = s.scalars(
                select(m.Consent.purpose_id).where(
                    m.Consent.person_id == person.id, m.Consent.withdrawn_at.is_(None)
                )
            ).all()
            return {
                "application": {
                    "name": person.full_name,
                    "email": seal_value(person.email),
                    "job_title": job.title,
                    "manager_user_id": str(manager.id),
                    "manager_name": manager.display_name,
                },
                "resume": seal_value(hide_identity(str(row.resume_text), person.full_name)),
                "requirements": job.requirements,
                "consented_purposes": sorted(set(consents)),
            }

    def add_up_score(
        self, application_ref: str, requirements: list[dict[str, Any]], matches: Any
    ) -> dict[str, Any]:
        """Add up the score and keep the proof behind it, encrypted, on the application."""
        rows = unseal(matches)
        levels = {r["id"]: r["level"] for r in rows}
        quotes = {r["id"]: r["quote"] for r in rows}
        total = score(requirements, levels)
        missing = not_shown(requirements, levels)
        with self.sessions.begin() as s:
            row = self._application(s, application_ref)
            row.score = total
            row.evaluation = [
                {**r, "level": levels.get(r["id"], "none"), "quote": quotes.get(r["id"])}
                for r in requirements
            ]
        return {"score": total, "not_shown": ", ".join(missing) or "Nothing"}

    def plan_interview(self, now: str) -> dict[str, Any]:
        """The first 11:00 slot at least two working days away."""
        day = datetime.fromisoformat(now).astimezone(INDIA).date()
        left = NOTICE_WORKING_DAYS
        while left:
            day += timedelta(days=1)
            left -= day.weekday() < 5
        start = datetime(day.year, day.month, day.day, INTERVIEW_HOUR, tzinfo=INDIA)
        end = start + timedelta(minutes=INTERVIEW_MINUTES)
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "shown": f"{start:%A} {start.day} {start:%B}, 11:00 am",
        }

    def close_declined(self, application_ref: str, now: str) -> dict[str, Any]:
        """Record when the answer was no, which starts the time to deletion (idempotent)."""
        with self.sessions.begin() as s:
            row = self._application(s, application_ref)
            row.declined_at = row.declined_at or datetime.fromisoformat(now)
            return {"declined_on": row.declined_at.date().isoformat()}

    def find_expired(self, as_of: str) -> dict[str, Any]:
        """Applicants turned down longer ago than retention.yaml allows."""
        days = int(self.categories()[RETENTION_CATEGORY]["days"])
        cutoff = date.fromisoformat(as_of[:10]) - timedelta(days=days)
        with self.sessions() as s:
            rows = s.execute(
                select(m.Application.ref, m.Application.declined_at).where(
                    m.Application.declined_at.is_not(None), m.Application.resume_text.is_not(None)
                )
            ).all()
        refs = [ref for ref, at in rows if at and at.astimezone(INDIA).date() < cutoff]
        return {"applications": refs, "count": len(refs)}

    def purge(self, application_refs: list[str]) -> dict[str, Any]:
        """Delete the resume, score, name and contact details, also from the finished run.

        The audit log keeps only references, so what was decided stays on record without saying
        about whom. Idempotent.
        """
        purged = []
        with self.sessions.begin() as s:
            for ref in application_refs:
                row = s.scalar(
                    select(m.Application).where(m.Application.ref == ref).with_for_update()
                )
                if row is None or row.resume_text is None or row.declined_at is None:
                    continue
                row.resume_text, row.evaluation, row.score = None, None, None
                self._forget_person(s, row)
                self._forget_runs(s, ref)
                purged.append(ref)
        return {"count": len(purged), "applications": purged}

    @staticmethod
    def _forget_person(s: Session, row: m.Application) -> None:
        """Clear the person, unless Relay also knows them as a hire or from another application."""
        for model, column in (
            (m.Employee, m.Employee.person_id),
            (m.Candidate, m.Candidate.person_id),
        ):
            if s.scalar(select(model.id).where(column == row.person_id)) is not None:
                return
        other = select(m.Application.id).where(
            m.Application.person_id == row.person_id,
            m.Application.id != row.id,
            or_(m.Application.resume_text.is_not(None), m.Application.declined_at.is_(None)),
        )
        if s.scalar(other) is None:
            person = s.get_one(m.Person, row.person_id)
            person.full_name, person.email, person.phone = DELETED, None, None

    @staticmethod
    def _forget_runs(s: Session, ref: str) -> None:
        """Clear what the finished hiring run held: context, step results and tasks."""
        runs = s.scalars(
            select(m.WorkflowRun).where(
                m.WorkflowRun.subject_type == "applicant",
                m.WorkflowRun.subject_id == ref,
                m.WorkflowRun.status.in_(_ENDED),
            )
        ).all()
        for run in runs:
            run.context = {
                "ctx": {},
                "trigger": {"application_ref": ref},
                "subject_label": DELETED,
            }
            for step in s.scalars(select(m.StepRun).where(m.StepRun.run_id == run.id)):
                step.input, step.output, step.error = None, None, None
            for task in s.scalars(select(m.HumanTask).where(m.HumanTask.run_id == run.id)):
                task.context_packet, task.reason = {}, None
                task.decision = {"option": (task.decision or {}).get("option")}
