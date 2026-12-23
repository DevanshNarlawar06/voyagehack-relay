"""Creating jobs and applications, shared by the API and the sample data loader."""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relay.db import models as m
from relay.hiring.scoring import Requirement, unfair_word
from relay.hiring.text import clean, without_name

EVENT = "candidate.applied"
SUBJECT = "applicant"
PURPOSE = "recruitment"
NOTICE = "dpdp_recruitment_v1"


class HiringRefused(ValueError):
    """The job or application cannot be created. The message is safe to show."""


def _ref(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def create_job(
    session: Session,
    *,
    title: str,
    department: str,
    location: str,
    manager: m.User,
    requirements: Sequence[Requirement],
    created_by: str,
) -> m.Job:
    """Open a job. A requirement about the person and not the work is refused."""
    for text in (title, *(r.text for r in requirements)):
        if word := unfair_word(text):
            raise HiringRefused(
                f"“{text}” uses “{word}”. Please describe the work, not the person."
            )
    if "manager" not in manager.roles:
        raise HiringRefused("Please choose a hiring manager.")
    job = m.Job(
        ref=_ref("JOB"),
        title=title,
        department=department,
        location=location,
        manager_user_id=manager.id,
        requirements=[{"id": f"r{i}", **r.model_dump()} for i, r in enumerate(requirements, 1)],
        open=True,
        created_by=created_by,
    )
    session.add(job)
    session.flush()
    return job


def create_application(
    session: Session, job: m.Job, *, full_name: str, email: str, resume: str, now: datetime
) -> m.Application:
    """Store an application and the consent to read it for this purpose. Resume text is encrypted."""
    if not job.open:
        raise HiringRefused("This job is closed.")
    text = clean(resume)
    already = session.scalar(
        select(m.Application.id)
        .join(m.Person, m.Person.id == m.Application.person_id)
        .where(m.Application.job_id == job.id, func.lower(m.Person.email) == email.lower())
    )
    if already is not None:
        raise HiringRefused("This person has already applied for this job.")
    person = m.Person(full_name=full_name, email=email)
    session.add(person)
    session.flush()
    session.add(
        m.Consent(
            person_id=person.id,
            purpose_id=PURPOSE,
            notice_version=NOTICE,
            granted_at=now,
            channel="web",
        )
    )
    row = m.Application(ref=_ref("APP"), job_id=job.id, person_id=person.id, resume_text=text)
    session.add(row)
    session.flush()
    return row


def reason_for_the_record(session: Session, task: m.HumanTask, reason: str) -> str:
    """A decision's reason without the applicant's name. Other workflows' reasons are unchanged.

    The audit log can never be edited, so a name written there would outlive the applicant's data.
    """
    run = session.get(m.WorkflowRun, task.run_id) if task.run_id else None
    if run is None or run.subject_type != SUBJECT:
        return reason
    name = session.scalar(
        select(m.Person.full_name)
        .join(m.Application, m.Application.person_id == m.Person.id)
        .where(m.Application.ref == run.subject_id)
    )
    return without_name(reason, name, "the applicant") if name else reason
