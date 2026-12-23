"""Finding talent: jobs, applications and one page per applicant.

HR sees everything. A hiring manager sees applicants for their own jobs, and the score only once
they have sent their interview notes, so it cannot colour what they write. Decisions are made as
tasks, never here.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import ApiServices, Auth, Authorizer, Db, Services
from relay.api.uploads import sniff_mime
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.dsl.model import WorkflowDefinition
from relay.core.engine.engine import TriggerRefused
from relay.core.registry.store import DefinitionStore
from relay.db import models as m
from relay.hiring import service
from relay.hiring.scoring import Importance, Level, Requirement
from relay.hiring.text import UnreadableResume, hide_identity, pdf_text
from relay.workflows import catalogue as words

router = APIRouter(prefix="/api/v1", tags=["finding talent"])

WORKFLOW = "hiring"
READ_JOBS, READ = "hiring.job.read", "hiring.application.read"
MAX_RESUME_BYTES = 5 * 1024 * 1024

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)]
Stage = Literal[
    "reading", "shortlist", "interview", "final_choice", "offer", "offer_sent", "declined", "stuck"
]


class JobIn(BaseModel):
    """A new open job."""

    title: Text
    department: Text
    location: Text
    manager_user_id: UUID
    requirements: list[Requirement] = Field(min_length=1, max_length=12)


class RequirementOut(Requirement):
    """A requirement with its id."""

    id: str


class JobOut(BaseModel):
    """A job and how many people are at each stage."""

    ref: str
    title: str
    department: str
    location: str
    manager_name: str
    open: bool
    requirements: list[RequirementOut]
    applicants: int
    stages: dict[Stage, int]


class HiringManagerOut(BaseModel):
    """Someone who can be the hiring manager for a job."""

    id: UUID
    name: str


class ApplicantOut(BaseModel):
    """An applicant in a list. `score` is empty while it is hidden or not ready."""

    ref: str
    name: str
    job_ref: str
    job_title: str
    applied_at: datetime
    stage: Stage
    score: int | None
    not_shown: list[str]
    run_id: UUID | None


class ProofOut(BaseModel):
    """How one requirement was judged, with the line that shows it."""

    text: str
    importance: Importance
    must_have: bool
    level: Level
    quote: str | None


class HiringStepOut(BaseModel):
    """What one step did for this applicant."""

    id: str
    title: str
    does: str
    agent: str | None
    role: str | None
    status: str
    finished_at: datetime | None
    sees: list[str]
    passes_on: list[str]


class DecisionOut(BaseModel):
    """A decision a person made."""

    title: str
    by: str
    option: str
    reason: str | None
    notes: str | None
    at: datetime | None


class ApplicantPageOut(ApplicantOut):
    """Everything about one application."""

    email: str | None
    manager_name: str
    resume: str | None
    resume_seen: str | None  # the same text as the agents got it, with personal details hidden
    score_hidden: bool
    proof: list[ProofOut]
    interview: str | None
    steps: list[HiringStepOut]
    decisions: list[DecisionOut]
    open_task_id: UUID | None  # the decision waiting for the person looking
    hire_ref: str | None


def _ctx(run: m.WorkflowRun | None) -> Mapping[str, Any]:
    ctx = run.context.get("ctx") if run else None
    return ctx if isinstance(ctx, Mapping) else {}


def stage_of(run: m.WorkflowRun | None, row: m.Application) -> Stage:
    """Where an application stands, read from its run."""
    ctx = _ctx(run)
    chosen = [(ctx.get(k) or {}).get("decision") for k in ("shortlist", "final")]
    if row.declined_at or "reject" in chosen:
        return "declined"
    if row.hire_ref:
        return "offer_sent"
    if run is not None and run.status in (m.RunStatus.FAILED, m.RunStatus.CANCELLED):
        return "stuck"
    if chosen[1] == "choose":
        return "offer"
    if "notes" in ctx:
        return "final_choice"
    if chosen[0] == "shortlist":
        return "interview"
    return "shortlist" if "result" in ctx else "reading"


def _runs(session: Session, refs: list[str]) -> dict[str, m.WorkflowRun]:
    """The hiring run per application."""
    rows = session.scalars(
        select(m.WorkflowRun)
        .where(m.WorkflowRun.definition_name == WORKFLOW, m.WorkflowRun.subject_id.in_(refs))
        .order_by(m.WorkflowRun.started_at)
    )
    return {run.subject_id: run for run in rows}


def _sees_all(auth: Authorizer) -> bool:
    """HR works on every job; a hiring manager only on their own."""
    return bool({"hr_ops", "hr_admin"} & set(auth.user.roles))


def _allowed_job(auth: Authorizer, job: m.Job | None) -> m.Job:
    if job is None or not (_sees_all(auth) or job.manager_user_id == auth.user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This was not found.")
    return job


def _job(session: Session, auth: Authorizer, ref: str) -> m.Job:
    return _allowed_job(auth, session.scalar(select(m.Job).where(m.Job.ref == ref)))


def _score_hidden(auth: Authorizer, job: m.Job, run: m.WorkflowRun | None) -> bool:
    """The hiring manager writes their notes before they see the score, whatever else they are."""
    return job.manager_user_id == auth.user.id and "notes" not in _ctx(run)


def _missing(row: m.Application) -> list[str]:
    return [p["text"] for p in row.evaluation or [] if p["must_have"] and p["level"] == "none"]


def _applicant(
    auth: Authorizer, row: m.Application, job: m.Job, name: str, run: m.WorkflowRun | None
) -> ApplicantOut:
    hidden = _score_hidden(auth, job, run)
    return ApplicantOut(
        ref=row.ref,
        name=name,
        job_ref=job.ref,
        job_title=job.title,
        applied_at=row.created_at,
        stage=stage_of(run, row),
        score=None if hidden else row.score,
        not_shown=[] if hidden else _missing(row),
        run_id=run.id if run else None,
    )


def _applicants(
    session: Session, auth: Authorizer, job_ref: str | None, q: str = ""
) -> list[ApplicantOut]:
    query = (
        select(m.Application, m.Job, m.Person.full_name)
        .join(m.Job, m.Job.id == m.Application.job_id)
        .join(m.Person, m.Person.id == m.Application.person_id)
        .where(m.Application.resume_text.is_not(None))  # deleted ones are gone from the list
        .order_by(m.Application.created_at.desc(), m.Application.ref)
    )
    if job_ref is not None:
        query = query.where(m.Job.ref == job_ref)
    if not _sees_all(auth):
        query = query.where(m.Job.manager_user_id == auth.user.id)
    rows = session.execute(query).all()
    if words_wanted := q.casefold().split():  # resumes are encrypted, so the search is done here
        rows = [
            found
            for found in rows
            if all(
                w in f"{found[2]} {found[1].title} {found[0].resume_text}".casefold()
                for w in words_wanted
            )
        ]
    runs = _runs(session, [row.ref for row, _, _ in rows])
    return [_applicant(auth, row, job, name, runs.get(row.ref)) for row, job, name in rows]


def _job_out(session: Session, job: m.Job, people: list[ApplicantOut]) -> JobOut:
    stages: dict[Stage, int] = {}
    mine = [p for p in people if p.job_ref == job.ref]
    for person in mine:
        stages[person.stage] = stages.get(person.stage, 0) + 1
    return JobOut(
        ref=job.ref,
        title=job.title,
        department=job.department,
        location=job.location,
        manager_name=session.get_one(m.User, job.manager_user_id).display_name,
        open=job.open,
        requirements=[RequirementOut.model_validate(r) for r in job.requirements],
        applicants=len(mine),
        stages=stages,
    )


def _audit(session: Session, auth: Authorizer, action: str, ref: str, data: dict[str, Any]) -> None:
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action=action,
            subject_type="job" if ref.startswith("JOB-") else service.SUBJECT,
            subject_id=ref,
            data=data,
        ),
    )


@router.get("/jobs")
def list_jobs(auth: Auth, session: Db) -> list[JobOut]:
    """Jobs, newest first. A manager sees the jobs they are hiring for."""
    auth.require(READ_JOBS)
    query = select(m.Job).order_by(m.Job.open.desc(), m.Job.created_at.desc())
    if not _sees_all(auth):
        query = query.where(m.Job.manager_user_id == auth.user.id)
    people = _applicants(session, auth, None)
    return [_job_out(session, job, people) for job in session.scalars(query)]


@router.get("/jobs/managers")
def list_hiring_managers(auth: Auth, session: Db) -> list[HiringManagerOut]:
    """People who can be the hiring manager for a job."""
    auth.require("hiring.job.create")
    users = session.scalars(
        select(m.User).where(m.User.roles.any("manager")).order_by(m.User.display_name)  # type: ignore[arg-type]
    )
    return [HiringManagerOut(id=u.id, name=u.display_name) for u in users]


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job(body: JobIn, auth: Auth, session: Db) -> JobOut:
    """Open a job with its requirements."""
    auth.require("hiring.job.create")
    manager = session.get(m.User, body.manager_user_id)
    if manager is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please choose a manager.")
    try:
        job = service.create_job(
            session,
            title=body.title,
            department=body.department,
            location=body.location,
            manager=manager,
            requirements=body.requirements,
            created_by=auth.user.email,
        )
    except service.HiringRefused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    _audit(session, auth, "hiring.job.create", job.ref, {"requirements": len(body.requirements)})
    session.commit()
    return _job_out(session, job, [])


@router.get("/jobs/{job_ref}")
def get_job(job_ref: str, auth: Auth, session: Db) -> JobOut:
    """One job."""
    auth.require(READ_JOBS)
    job = _job(session, auth, job_ref)
    return _job_out(session, job, _applicants(session, auth, job.ref))


@router.get("/applications")
def list_applications(
    auth: Auth, session: Db, job_ref: str | None = None, q: str = Query(default="", max_length=100)
) -> list[ApplicantOut]:
    """Applicants, newest first. `q` looks for a name, a job title or words in the resume."""
    auth.require(READ)
    return _applicants(session, auth, job_ref, q)


def _resume_text(pasted: str | None, upload: UploadFile | None) -> str:
    if upload is None or not upload.filename:
        return pasted or ""
    data = upload.file.read(MAX_RESUME_BYTES + 1)
    if len(data) > MAX_RESUME_BYTES:
        raise UnreadableResume("The file is larger than 5 MB.")
    if sniff_mime(data) != "application/pdf":
        raise UnreadableResume("Please upload a PDF, or paste the text.")
    return pdf_text(data)


@router.post("/jobs/{job_ref}/applications", status_code=status.HTTP_201_CREATED)
def create_application(
    job_ref: str,
    auth: Auth,
    session: Db,
    services: Services,
    full_name: Annotated[Text, Form()],
    email: Annotated[Email, Form()],
    consent: Annotated[bool, Form()],
    resume_text: Annotated[str | None, Form(max_length=60_000)] = None,
    resume: Annotated[UploadFile | None, File()] = None,
) -> ApplicantOut:
    """Add an application and start its hiring workflow. The applicant must have agreed."""
    auth.require("hiring.application.create")
    if services.engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Workflows are not running.")
    if not consent:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The applicant has to agree before their resume is read.",
        )
    job = _job(session, auth, job_ref)
    session.refresh(job, with_for_update=True)  # so the same person cannot be added twice at once
    try:
        row = service.create_application(
            session,
            job,
            full_name=full_name,
            email=email,
            resume=_resume_text(resume_text, resume),
            now=services.clock(),
        )
    except (service.HiringRefused, UnreadableResume) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    _audit(session, auth, "hiring.application.create", row.ref, {"job_ref": job.ref})
    session.commit()  # the engine works in its own transaction
    try:
        services.engine.handle_event(
            service.EVENT,
            {"application_ref": row.ref, "subject_label": full_name},
            actor=f"human:{auth.user.email}",
            subject_id=row.ref,
        )
    except TriggerRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    return _applicant(auth, row, job, full_name, _runs(session, [row.ref]).get(row.ref))


def _definition(session: Session, run: m.WorkflowRun) -> WorkflowDefinition:
    return DefinitionStore().get(session, run.definition_name, run.definition_version)


def _steps(session: Session, run: m.WorkflowRun, wf: WorkflowDefinition) -> list[HiringStepOut]:
    labels = words.workflow_info(WORKFLOW).labels
    done = {
        s.step_id: s for s in session.scalars(select(m.StepRun).where(m.StepRun.run_id == run.id))
    }
    out = []
    for step in wf.flat_steps():
        info = words.step_info(WORKFLOW, step)
        state = done.get(step.id)
        out.append(
            HiringStepOut(
                id=step.id,
                title=info.title,
                does=info.does,
                agent=words.agent_of(WORKFLOW, step),
                role=step.task.assignee_role if step.task else None,
                status=state.status.value if state else "pending",
                finished_at=state.finished_at if state else None,
                sees=[labels.get(f, words.humanize(f)) for f in words.given(step)],
                passes_on=[labels.get(f, words.humanize(f)) for f in step.outputs],
            )
        )
    return out


def _decisions(
    session: Session, run: m.WorkflowRun, wf: WorkflowDefinition, hidden: bool
) -> list[DecisionOut]:
    titles = {s.id: words.step_info(WORKFLOW, s).title for s in wf.flat_steps()}
    rows = session.execute(
        select(m.HumanTask, m.StepRun.step_id, m.User.display_name)
        .join(m.StepRun, m.StepRun.id == m.HumanTask.step_run_id)
        .join(m.User, m.User.id == m.HumanTask.decided_by)
        .where(m.HumanTask.run_id == run.id, m.HumanTask.status == m.HumanTaskStatus.DECIDED)
        .order_by(m.HumanTask.decided_at, m.HumanTask.created_at)
    ).all()
    out = []
    for task, step_id, name in rows:
        decision = task.decision or {}
        output = decision.get("output") or {}
        out.append(
            DecisionOut(
                title=titles.get(step_id, words.humanize(step_id)),
                by=name,
                option=output.get("recommendation") or str(decision.get("option")),
                # HR's reasoning would colour the interviewer's notes as much as the score.
                reason=None if hidden else task.reason,
                notes=output.get("notes"),
                at=task.decided_at,
            )
        )
    return out


def _my_task(session: Session, run: m.WorkflowRun, user: m.User) -> UUID | None:
    return session.scalar(
        select(m.HumanTask.id).where(
            m.HumanTask.run_id == run.id,
            m.HumanTask.status.in_((m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)),
            m.HumanTask.assignee_role.in_(user.roles),
            m.HumanTask.assignee_user_id.is_(None) | (m.HumanTask.assignee_user_id == user.id),
        )
    )


@router.get("/applications/{ref}")
def get_application(ref: str, auth: Auth, session: Db) -> ApplicantPageOut:
    """One applicant: resume, score with its proof, what each step did and who decided what."""
    auth.require(READ)
    row = session.scalar(select(m.Application).where(m.Application.ref == ref))
    job = _allowed_job(auth, session.get(m.Job, row.job_id) if row else None)
    assert row is not None
    person = session.get_one(m.Person, row.person_id)
    run = _runs(session, [ref]).get(ref)
    hidden = _score_hidden(auth, job, run)
    wf = _definition(session, run) if run else None
    proof = [] if hidden else (row.evaluation or [])
    return ApplicantPageOut(
        **_applicant(auth, row, job, person.full_name, run).model_dump(),
        email=person.email,
        manager_name=session.get_one(m.User, job.manager_user_id).display_name,
        resume=row.resume_text,
        resume_seen=hide_identity(row.resume_text, person.full_name) if row.resume_text else None,
        score_hidden=hidden,
        proof=[ProofOut(**{k: p[k] for k in ProofOut.model_fields}) for p in proof],
        interview=(_ctx(run).get("interview") or {}).get("shown"),
        steps=_steps(session, run, wf) if run and wf else [],
        decisions=_decisions(session, run, wf, hidden) if run and wf else [],
        open_task_id=_my_task(session, run, auth.user) if run else None,
        hire_ref=row.hire_ref,
    )


def chosen_application(session: Session, ref: str) -> tuple[m.Application, m.WorkflowRun]:
    """A locked application whose hiring manager said yes and that has no offer yet, or 409."""
    row = session.scalar(select(m.Application).where(m.Application.ref == ref).with_for_update())
    run = _runs(session, [ref]).get(ref)
    if row is None or run is None or stage_of(run, row) != "offer":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "An offer needs the hiring manager's yes first, and can be made only once.",
        )
    return row, run


def record_offer(services: ApiServices, run_id: UUID, hire_ref: str, actor: str) -> None:
    """Tell the hiring workflow that HR prepared the offer. Call after committing."""
    if services.engine is not None:
        services.engine.record_subject_action(
            run_id, "offer.drafted", {"candidate_ref": hire_ref}, actor=actor
        )
