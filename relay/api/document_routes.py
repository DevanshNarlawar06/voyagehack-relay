"""The joiner's documents for HR: where each one stands, and opening the file to check it by hand."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from relay.api import document_checks, uploads
from relay.api.deps import Auth, Db, Services
from relay.core.audit.writer import AuditEntry, append_event
from relay.core.policy import SubjectRef
from relay.db import models as m

router = APIRouter(prefix="/api/v1", tags=["documents"])

READ, OPEN = "documents.read", "documents.open"


@router.get("/employees/{employee_id}/documents")
def employee_documents(
    employee_id: UUID, auth: Auth, session: Db
) -> list[document_checks.DocumentCheck]:
    """Where each of an employee's documents stands."""
    auth.require(READ, subject=SubjectRef(type="employee", id=str(employee_id)))
    employee = session.get(m.Employee, employee_id)
    if employee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This employee was not found.")
    run = document_checks.onboarding_run(session, employee_id)
    return document_checks.checklist(session, employee.person_id, run)


@router.get("/runs/{run_id}/documents")
def run_documents(run_id: UUID, auth: Auth, session: Db) -> list[document_checks.DocumentCheck]:
    """Where the joiner's documents stand on an onboarding run. Empty for any other run."""
    auth.require(READ, subject=SubjectRef(type="run", id=str(run_id)))
    run = session.get(m.WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This run was not found.")
    person_id = document_checks.person_of_run(session, run)
    return [] if person_id is None else document_checks.checklist(session, person_id, run)


@router.get("/documents/{document_id}/file", response_class=Response)
def open_document(document_id: UUID, auth: Auth, session: Db, services: Services) -> Response:
    """Return the uploaded file. Each opening is on the audit log: who, and which document id."""
    subject = SubjectRef(type="document", id=str(document_id))
    auth.require(READ, subject=subject)
    found = session.execute(
        select(m.Document.person_id, m.Document.storage_ref).where(m.Document.id == document_id)
    ).first()
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This document was not found.")
    # Opening uses the person's data, so the policy also needs the consents that stand today.
    consents = session.scalars(
        select(m.Consent.purpose_id).where(
            m.Consent.person_id == found.person_id, m.Consent.withdrawn_at.is_(None)
        )
    )
    auth.require(OPEN, subject=subject, attributes={"consented_purposes": list(consents)})
    try:
        data, mime = uploads.read_file(services.storage_dir, found.storage_ref)
    except uploads.FileGone as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    append_event(
        session,
        AuditEntry(
            actor_type=m.ActorType.HUMAN,
            actor_id=f"human:{auth.user.email}",
            action="documents.opened",
            subject_type=subject.type,
            subject_id=subject.id,
        ),
    )
    session.commit()  # the record is kept before the file leaves
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
