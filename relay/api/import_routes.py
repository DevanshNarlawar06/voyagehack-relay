"""Bring people in from another HR system: check the files first, then import them.

Files are read in memory and never stored. Checking returns a fingerprint, and importing needs the
same one, so what is saved is what HR looked at. New hires still go to the offer approver, and
applicants enter the normal hiring workflow: an import skips no decision.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import Auth, Db, Services
from relay.api.hiring_routes import draft_offer, managers_of
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.engine.engine import TriggerRefused
from relay.data_import.columns import KINDS, Choice, Kind, Table, missing, recognise, specs
from relay.data_import.plan import Issue, Level, Plan, make_plan, totals
from relay.data_import.save import lock_imports, save_people
from relay.data_import.tables import MAX_TOTAL_BYTES, ImportRefused, Upload, read_files
from relay.db import models as m
from relay.hiring import service

router = APIRouter(prefix="/api/v1/imports", tags=["imports"])

IMPORT = "data.import"
MAX_ISSUES = 300
_CHOICES = TypeAdapter(dict[str, Choice])


class FieldOut(BaseModel):
    """Something a column can hold."""

    name: str
    label: str
    required: bool


class KindOut(BaseModel):
    """A kind of table, for the screen's menus."""

    name: Kind
    label: str
    fields: list[FieldOut]


class ColumnOut(BaseModel):
    """One column in the file, and what Relay takes it for."""

    header: str
    field: str | None


class TableOut(BaseModel):
    """One recognised sheet or file."""

    source: str
    kind: Kind | None
    columns: list[ColumnOut]
    missing: list[str]
    rows: int
    new: int
    already: int
    skipped: int


class IssueOut(BaseModel):
    """Something HR should look at."""

    source: str
    row: int | None
    who: str
    level: Level
    message: str


class LeftOutOut(BaseModel):
    """A file that was not used."""

    name: str
    why: str


class CheckOut(BaseModel):
    """What an import would do. Nothing has been saved."""

    fingerprint: str
    ready: bool
    totals: dict[str, int]
    tables: list[TableOut]
    issues: list[IssueOut]
    issues_total: int
    left_out: list[LeftOutOut]
    kinds: list[KindOut]


class ImportedOut(BaseModel):
    """What was saved."""

    totals: dict[str, int]
    not_started: list[str]  # applicants who were saved but whose hiring did not start


def _kinds() -> list[KindOut]:
    return [
        KindOut(
            name=kind,
            label=specs()[kind].label,
            fields=[
                FieldOut(name=n, label=f.label, required=f.required)
                for n, f in specs()[kind].fields.items()
            ],
        )
        for kind in KINDS
    ]


def _read(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    out, total = [], 0
    for upload in files:
        data = upload.file.read(MAX_TOTAL_BYTES - total + 1)
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ImportRefused("These files are too large together. Please import them in parts.")
        out.append(((upload.filename or "file")[:200], data))
    return out


def _plan(
    session: Session, services: Services, files: list[UploadFile], choices: str, agreed: bool
) -> tuple[Plan, list[Table], Upload, str]:
    """Read and check the upload. The fingerprint covers the files and every choice made."""
    try:
        chosen = _CHOICES.validate_json(choices or "{}")
    except ValidationError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The column choices could not be read."
        ) from None
    try:
        raw = _read(files)
        upload = read_files(raw)
    except ImportRefused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    mark = hashlib.sha256()
    for name, data in raw:
        mark.update(hashlib.sha256(name.encode()).digest() + hashlib.sha256(data).digest())
    mark.update(json.dumps([json.loads(choices or "{}"), agreed], sort_keys=True).encode())
    tables = [recognise(t, chosen.get(t.source)) for t in upload.tables]
    plan = make_plan(session, tables, upload, today=services.clock().date(), agreed=agreed)
    return plan, tables, upload, mark.hexdigest()


def _table(plan: Plan, table: Table) -> TableOut:
    counts = plan.counts[table.source]
    return TableOut(
        source=table.source,
        kind=table.kind,
        columns=[
            ColumnOut(header=h, field=f)
            for h, f in zip(table.headers, table.columns, strict=True)
            if h
        ],
        missing=missing(table),
        rows=len(table.rows),
        new=counts.new,
        already=counts.already,
        skipped=counts.skipped,
    )


def _issue(issue: Issue) -> IssueOut:
    return IssueOut(
        source=issue.source,
        row=issue.row,
        who=issue.who,
        level=issue.level,
        message=issue.message,
    )


@router.post("/check")
def check_import(
    auth: Auth,
    session: Db,
    services: Services,
    files: Annotated[list[UploadFile], File()],
    choices: Annotated[str, Form(max_length=100_000)] = "{}",
    agreed: Annotated[bool, Form()] = False,
) -> CheckOut:
    """Read the files and say what an import would do. Saves nothing."""
    auth.require(IMPORT)
    plan, tables, upload, mark = _plan(session, services, files, choices, agreed)
    issues = sorted(plan.issues, key=lambda i: i.level != "skipped")  # what was skipped first
    return CheckOut(
        fingerprint=mark,
        ready=plan.has_work,
        totals=dict(totals(plan)),
        tables=[_table(plan, t) for t in tables],
        issues=[_issue(i) for i in issues[:MAX_ISSUES]],
        issues_total=len(issues),
        left_out=[LeftOutOut(name=n, why=w) for n, w in upload.left_out],
        kinds=_kinds(),
    )


def _save_hires(session: Session, plan: Plan) -> None:
    managers = {x.employee_code: x for x in managers_of(session)} if plan.hires else {}
    for hire in plan.hires:
        person = m.Person(full_name=hire.name, email=hire.email)
        session.add(person)
        session.flush()
        draft_offer(
            session,
            person,
            role_title=hire.role_title,
            grade=hire.grade,
            manager=managers[hire.manager_code],
            joining_date=hire.joining_date,
            annual_ctc_inr=hire.annual_pay,
        )


@router.post("", status_code=status.HTTP_201_CREATED)
def run_import(
    auth: Auth,
    session: Db,
    services: Services,
    files: Annotated[list[UploadFile], File()],
    fingerprint: Annotated[str, Form(max_length=64)],
    choices: Annotated[str, Form(max_length=100_000)] = "{}",
    agreed: Annotated[bool, Form()] = False,
) -> ImportedOut:
    """Import the files that were checked. Rows that were skipped stay out; running twice adds nothing."""
    auth.require(IMPORT)
    lock_imports(session)
    plan, _, _, mark = _plan(session, services, files, choices, agreed)
    if mark != fingerprint:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The files or choices changed. Please check them again."
        )
    if plan.applicants and services.engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Workflows are not running.")
    now = services.clock()
    actor = f"human:{auth.user.email}"
    save_people(session, plan, today=now.date())
    _save_hires(session, plan)
    applications: list[tuple[str, str]] = []
    for row in plan.applicants:
        job = session.scalars(select(m.Job).where(m.Job.ref == row.job_ref)).one()
        made = service.create_application(
            session, job, full_name=row.name, email=row.email, resume=row.resume, now=now
        )
        applications.append((made.ref, row.name))
    saved = dict(totals(plan))
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=actor,
            action=IMPORT,
            subject_type="import",
            subject_id=mark[:16],
            # Counts only: the audit log can never be edited, so no names or file names.
            data={
                "totals": saved,
                "skipped": sum(c.skipped for c in plan.counts.values()),
                "files_sha256": mark,
                "applicants_agreed": agreed,
            },
        ),
    )
    session.commit()  # the engine works in its own transaction
    not_started = []
    for ref, name in applications:
        assert services.engine is not None
        try:
            services.engine.handle_event(
                service.EVENT,
                {"application_ref": ref, "subject_label": name},
                actor=actor,
                subject_id=ref,
            )
        except TriggerRefused:
            not_started.append(name)
    return ImportedOut(totals=saved, not_started=not_started)
