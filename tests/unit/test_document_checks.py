"""HR's document checklist and opening an uploaded file."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api import uploads
from relay.core.audit.verifier import verify_chain
from relay.db import models as m
from tests.unit.test_uploads_chat import JPG, PDF, World

pytestmark = pytest.mark.db
S = m.StepStatus


class Joiner(World):
    """A joiner part way through onboarding."""

    def __init__(self, session: Session, tmp_path: Path) -> None:
        super().__init__(session, tmp_path)
        self.employee = m.Employee(person_id=self.person.id, state=m.EmployeeState.PRE_HIRE)
        session.add(self.employee)
        session.flush()
        self.run.context = {"ctx": {"employee": {"employee_id": str(self.employee.id)}}}
        session.flush()

    def send(self, *categories: str, taken: bool = True) -> dict[str, str]:
        """Upload through the real route, and let the run take the files in as the engine does."""
        response = self.upload(
            self.token(),
            data={"categories": list(categories)},
            files=[("files", ("x.pdf", PDF, "application/pdf")) for _ in categories],
        )
        assert response.status_code == 201, response.text
        documents = response.json()["documents"]
        if taken:
            ctx = {**self.run.context["ctx"], "upload": {"documents": documents}}
            self.run.context = {"ctx": ctx}
            self.session.flush()
        return {d["category"]: d["id"] for d in documents}

    def step(self, step_id: str, status: S, **values: Any) -> m.StepRun:
        row = m.StepRun(
            run_id=self.run.id, step_id=step_id, kind=m.StepKind.RULE, status=status, **values
        )
        self.session.add(row)
        self.session.flush()
        return row

    def statuses(self, path: str | None = None) -> dict[str, str]:
        url = path or f"/api/v1/employees/{self.employee.id}/documents"
        response = self.login("hr_ops").get(url)
        assert response.status_code == 200, response.text
        return {row["category"]: row["status"] for row in response.json()}


@pytest.fixture
def joiner(db_session: Session, tmp_path: Path) -> Iterator[Joiner]:
    yield Joiner(db_session, tmp_path)


def test_what_was_asked_for_and_never_came_is_listed(joiner: Joiner) -> None:
    assert joiner.statuses() == dict.fromkeys(("pan", "aadhaar", "bank_proof"), "not_received")
    joiner.send("pan")
    joiner.step("extract_documents", S.RUNNING)
    run = joiner.statuses(f"/api/v1/runs/{joiner.run.id}/documents")
    assert run == joiner.statuses()
    assert run == {"pan": "being_checked", "aadhaar": "not_received", "bank_proof": "not_received"}


@pytest.mark.parametrize(
    ("fields", "needs_a_look"),
    [
        (["pan.name"], {"pan"}),
        (["dob"], {"pan", "aadhaar"}),
        (["joining_date"], {"other"}),
        ([], {"pan", "aadhaar", "bank_proof", "other"}),
    ],
)
def test_a_conflict_points_at_the_documents_that_disagree(
    joiner: Joiner, fields: list[str], needs_a_look: set[str]
) -> None:
    joiner.send("pan", "aadhaar", "bank_proof", "other")
    step = joiner.step("cross_check", S.WAITING_HUMAN, error={"fields": fields})
    flagged = {c for c, status in joiner.statuses().items() if status == "needs_a_look"}
    assert flagged == needs_a_look
    # HR settles it: the step keeps its old error, and every document is verified.
    step.status = S.SUCCEEDED
    joiner.session.flush()
    assert set(joiner.statuses().values()) == {"verified"}


def test_a_run_that_ended_unchecked_needs_a_look(joiner: Joiner) -> None:
    joiner.send("pan", "aadhaar", "bank_proof")
    joiner.run.status = m.RunStatus.FAILED
    joiner.session.flush()
    assert set(joiner.statuses().values()) == {"needs_a_look"}


def test_a_dated_document_stays_verified_and_a_deleted_one_cannot_be_opened(
    joiner: Joiner,
) -> None:
    ids = joiner.send("pan", taken=False)
    assert joiner.statuses()["pan"] == "needs_a_look"  # no run is checking it
    row = joiner.session.get(m.Document, uuid.UUID(ids["pan"]))
    assert row is not None
    row.validation, row.storage_ref = {"verified_at": "2026-12-01T10:00:00+00:00"}, "purged"
    joiner.session.flush()
    hr = joiner.login("hr_ops")
    first = hr.get(f"/api/v1/employees/{joiner.employee.id}/documents").json()[0]
    assert (first["status"], first["can_open"]) == ("verified", False)
    assert hr.get(f"/api/v1/documents/{ids['pan']}/file").status_code == 404


def test_a_file_replaced_before_the_run_took_it_in_is_left_out(joiner: Joiner) -> None:
    joiner.send("pan", taken=False)
    kept = joiner.send("pan")
    rows = joiner.login("hr_ops").get(f"/api/v1/employees/{joiner.employee.id}/documents").json()
    assert [r["id"] for r in rows if r["category"] == "pan"] == [kept["pan"]]


@pytest.mark.parametrize("role", ["hr_ops", "hr_admin"])
def test_hr_opens_the_file_and_the_opening_is_recorded(joiner: Joiner, role: str) -> None:
    document = joiner.send("pan")["pan"]
    response = joiner.login(role).get(f"/api/v1/documents/{document}/file")
    assert (response.status_code, response.content) == (200, PDF)
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    event = joiner.session.scalars(
        select(m.AuditEvent).where(m.AuditEvent.action == "documents.opened")
    ).one()
    assert event.subject_id == document
    assert event.actor_id.startswith("human:")
    assert not event.data
    assert verify_chain(joiner.session).ok


@pytest.mark.parametrize("role", ["auditor", "manager", "employee", "it_ops"])
def test_others_are_refused_and_nothing_is_opened(joiner: Joiner, role: str) -> None:
    document = joiner.send("pan")["pan"]
    client = joiner.login(role)
    for path in (
        f"documents/{document}/file",
        f"employees/{joiner.employee.id}/documents",
        f"runs/{joiner.run.id}/documents",
    ):
        assert client.get(f"/api/v1/{path}").status_code == 403
    assert joiner.client.get(f"/api/v1/documents/{document}/file").status_code == 401
    opened = select(m.AuditEvent).where(m.AuditEvent.action == "documents.opened")
    assert joiner.session.scalars(opened).all() == []


def test_a_file_stays_closed_once_consent_is_withdrawn(joiner: Joiner) -> None:
    document = joiner.send("pan")["pan"]
    consent = joiner.session.scalars(
        select(m.Consent).where(m.Consent.person_id == joiner.person.id)
    ).one()
    consent.withdrawn_at = consent.granted_at
    joiner.session.flush()
    assert joiner.login("hr_ops").get(f"/api/v1/documents/{document}/file").status_code == 403


def test_unknown_ids_are_not_found(joiner: Joiner) -> None:
    hr, nobody = joiner.login("hr_ops"), uuid.uuid4()
    for path in (f"documents/{nobody}/file", f"employees/{nobody}/documents", f"runs/{nobody}/documents"):  # fmt: skip
        assert hr.get(f"/api/v1/{path}").status_code == 404


def test_read_file_stays_inside_the_store_and_judges_by_bytes(tmp_path: Path) -> None:
    store = tmp_path / "docs"
    assert uploads.read_file(store, uploads.store_file(store, JPG)) == (JPG, "image/jpeg")
    (tmp_path / "secret").write_text("x")
    for ref in ("../secret", str(tmp_path / "secret"), "purged", uuid.uuid4().hex):
        with pytest.raises(uploads.FileGone):
            uploads.read_file(store, ref)
    with pytest.raises(uploads.FileGone):
        uploads.read_file(store, uploads.store_file(store, b"<html>"))
