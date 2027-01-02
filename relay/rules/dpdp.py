"""DPDP data request rules (PRD 14, issue #78), added through the extension points only.

A data principal asks to see, correct or erase their data. These rules check the request, build
the access package (sealed in ctx, opened only for delivery) and record the outcome. Correction
and erasure are decided by people in the workflow. What they decide is carried out here, and the
result says what was changed, erased, kept and why, so a request never claims more than was done.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from relay.core.engine.sealed import seal_value, unseal
from relay.core.errors import PermanentError
from relay.db import models as m
from relay.rules.employment import current_employment
from relay.rules.retention import PURGED, RetentionRules, keep_until, verified_on

OPEN, IN_PROGRESS = "open", "in_progress"
OUTCOMES = {
    "exported": (
        "completed",
        "Your data export has been prepared. HR will send it to you and confirm.",
    ),
    "approve": (
        "completed",
        "Your correction was approved. HR will make it and confirm when done.",
    ),
    "reject": (
        "rejected",
        "Your correction request was reviewed and not made. HR will explain why.",
    ),
    "erase": (
        "completed",
        "Your erasure was approved. HR will erase what the law lets us delete and confirm.",
    ),
    "refuse_retention": (
        "rejected",
        "Your erasure request was reviewed. The data must be kept by law for now; HR will explain.",
    ),
}
# Corrections Relay makes itself once approved. Anything else needs a person: pay, job details and
# bank or tax numbers are changed only from evidence.
CORRECTABLE = {
    "full_name": "Name",
    "phone": "Phone",
    "email": "Personal email",
    "dob": "Date of birth",
}
COMPLETED, PARTLY, REJECTED = "completed", "partly_completed", "rejected"
# Fields held encrypted: the export says they are held, never their values.
_SENSITIVE = ("phone", "dob", "pan", "bank_account")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class DpdpRules:
    """Data request rule functions bound to the database."""

    def __init__(
        self, sessions: sessionmaker[Session], retention: RetentionRules | None = None
    ) -> None:
        """Bind the database, and the retention rules that say what may be erased."""
        self.sessions = sessions
        self.retention = retention

    def functions(self) -> dict[str, Callable[..., Mapping[str, Any]]]:
        """Name -> function, as workflows reference them in `uses`."""
        return {
            "rules.dpdp.verify_requester": self.verify_requester,
            "rules.dpdp.build_export": self.build_export,
            "rules.dpdp.close_request": self.close_request,
            "rules.dpdp.read_correction": self.read_correction,
            "rules.dpdp.apply_correction": self.apply_correction,
            "rules.dpdp.plan_erasure": self.plan_erasure,
            "rules.dpdp.carry_out_erasure": self.carry_out_erasure,
            "rules.dpdp.finish_request": self.finish_request,
        }

    @staticmethod
    def _request(s: Session, data_request_id: str) -> m.DataRequest:
        row = s.get(m.DataRequest, uuid.UUID(data_request_id))
        if row is None:
            raise PermanentError(f"no data request {data_request_id}")
        return row

    def verify_requester(self, data_request_id: str) -> dict[str, Any]:
        """The request exists, is open and names a person; it moves to in progress (idempotent)."""
        with self.sessions.begin() as s:
            row = self._request(s, data_request_id)
            if row.status not in (OPEN, IN_PROGRESS):
                raise PermanentError(f"data request {data_request_id} is already {row.status}")
            person = s.get(m.Person, row.person_id)
            if person is None:
                raise PermanentError("the request names no person")
            row.status = IN_PROGRESS
            return {
                "person_id": str(person.id),
                "type": row.type.value,
                "full_name": person.full_name,
                "email": person.email,
                "details": row.details or "",
            }

    def build_export(self, data_request_id: str) -> dict[str, Any]:
        """The person's own record, sealed: what Relay holds about them and why (access right)."""
        with self.sessions() as s:
            row = self._request(s, data_request_id)
            person = s.get(m.Person, row.person_id)
            assert person is not None
            employee = current_employment(s, person.id)
            consents = s.scalars(select(m.Consent).where(m.Consent.person_id == person.id)).all()
            documents = s.scalars(select(m.Document).where(m.Document.person_id == person.id)).all()
            lifecycle = (
                s.scalars(
                    select(m.LifecycleEvent)
                    .where(m.LifecycleEvent.employee_id == employee.id)
                    .order_by(m.LifecycleEvent.created_at)
                ).all()
                if employee
                else []
            )
            leave = (
                s.scalars(
                    select(m.LeaveEntry)
                    .where(m.LeaveEntry.employee_id == employee.id)
                    .order_by(m.LeaveEntry.start_date)
                ).all()
                if employee
                else []
            )
            chat_apps = s.scalars(
                select(m.ChatAccount.app)
                .join(m.User, m.User.id == m.ChatAccount.user_id)
                .where(m.User.person_id == person.id)
                .order_by(m.ChatAccount.app)
            ).all()
            package: dict[str, Any] = {
                "person": {"full_name": person.full_name, "email": person.email},
                "identifiers_held": [f for f in _SENSITIVE if getattr(person, f, None)],
                "employment": {
                    "employee_code": employee.employee_code,
                    "state": employee.state.value,
                    "role_title": employee.role_title,
                    "department": employee.department,
                    "joining_date": employee.joining_date.isoformat()
                    if employee.joining_date
                    else None,
                }
                if employee
                else None,
                "chat_apps_connected": list(chat_apps),
                "consents": [
                    {
                        "purpose": c.purpose_id,
                        "notice": c.notice_version,
                        "withdrawn_at": _iso(c.withdrawn_at),
                    }
                    for c in consents
                ],
                "documents": [
                    {
                        "category": d.category.value,
                        "kept_until": d.retention_until.isoformat() if d.retention_until else None,
                    }
                    for d in documents
                ],
                "lifecycle": [{"event": e.event_type, "at": _iso(e.created_at)} for e in lifecycle],
                "leave": [
                    {
                        "record": e.entry.value,
                        "type": e.leave_type.value,
                        "days": float(e.days),
                        "from": e.start_date.isoformat(),
                        "to": e.end_date.isoformat(),
                        "cancelled": e.cancelled_at is not None,
                    }
                    for e in leave
                ],
            }
        summary = {
            "consents": len(package["consents"]),
            "documents": len(package["documents"]),
            "lifecycle_events": len(package["lifecycle"]),
            "leave_records": len(package["leave"]),
        }
        return {"package": seal_value(package), "summary": summary}

    def close_request(self, data_request_id: str, outcome: str) -> dict[str, Any]:
        """Record how the request ended and the message the person gets (idempotent)."""
        if outcome not in OUTCOMES:
            raise PermanentError(f"unknown outcome {outcome}")
        status, message = OUTCOMES[outcome]
        with self.sessions.begin() as s:
            row = self._request(s, data_request_id)
            row.status = status
        return {"status": status, "outcome": outcome, "message": message}

    # ------------------------------------------------------------ corrections

    def read_correction(self, data_request_id: str) -> dict[str, Any]:
        """What the person asked to change, next to what the record says. Both values are sealed."""
        with self.sessions() as s:
            row = self._request(s, data_request_id)
            person = s.get(m.Person, row.person_id)
            assert person is not None
            known = row.field in CORRECTABLE
            return {
                "field": row.field if known else None,
                "label": CORRECTABLE.get(row.field or "", "Something else"),
                "current": seal_value(str(getattr(person, str(row.field)) or "Not set"))
                if known
                else None,
                "requested": seal_value(row.new_value) if row.new_value else None,
            }

    def apply_correction(
        self, data_request_id: str, field: str | None = None, new_value: Any = None
    ) -> dict[str, Any]:
        """Make an approved correction and read it back (idempotent).

        `field` and `new_value` are what HR entered, for a request written in the person's own
        words. Without a field Relay can change itself, a person has to do it: `by_hand`.
        """
        with self.sessions.begin() as s:
            row = self._request(s, data_request_id)
            person = s.get(m.Person, row.person_id, with_for_update=True)
            assert person is not None
            name = field or row.field
            value = str(unseal(new_value) or row.new_value or "").strip()
            if name not in CORRECTABLE or not value:
                return {"applied": False, "by_hand": True, "field": None, "elsewhere": []}
            setattr(person, name, value)
            s.flush()
            s.refresh(person)
            if getattr(person, name) != value:
                raise PermanentError("the correction was written but did not stay")
            elsewhere = []
            if name == "full_name":
                for user in s.scalars(select(m.User).where(m.User.person_id == person.id)):
                    user.display_name = value
                employee = current_employment(s, person.id)
                if employee is not None and employee.employee_code:
                    elsewhere = ["Company directory"]  # it has no way to be told a new name
            return {
                "applied": True,
                "by_hand": False,
                "field": CORRECTABLE[name],
                "elsewhere": elsewhere,
            }

    # ------------------------------------------------------------ erasure

    def _sort_for_erasure(
        self, s: Session, person_id: uuid.UUID, today: date
    ) -> tuple[list[m.Document], list[dict[str, Any]]]:
        """The documents the retention rules let go today, and everything that has to stay."""
        if self.retention is None:
            raise PermanentError("the retention rules are not available")
        rules = self.retention.categories()
        employee = current_employment(s, person_id)
        state = employee.state if employee else None
        last_day = employee.last_working_day if employee else None
        going: list[m.Document] = []
        staying: list[dict[str, Any]] = []
        for doc in s.scalars(
            select(m.Document).where(
                m.Document.person_id == person_id, m.Document.storage_ref != PURGED
            )
        ):
            rule = rules.get(doc.category.value)
            rule = rule if isinstance(rule, Mapping) else {}
            until = keep_until(rule, state.value if state else None, last_day, verified_on(doc))
            if until is not None and until < today:
                going.append(doc)
                continue
            in_use = state is not None and state.value in rule.get("while", [])
            why = (
                "needed while they work here"
                if in_use
                else str(rule.get("source") or "no rule yet")
            )
            staying.append(
                {
                    "what": f"Document: {doc.category.value.replace('_', ' ')}",
                    "until": until.isoformat() if until else None,
                    "why": why,
                }
            )
        if employee is not None:
            left = state is m.EmployeeState.EXITED
            staying.append(
                {
                    "what": "Employment, pay and identity record",
                    "until": None,
                    "why": "payroll and tax records, which HR must review"
                    if left
                    else "needed while they work here",
                }
            )
        return going, staying

    @staticmethod
    def _elsewhere(s: Session, person_id: uuid.UUID) -> list[str]:
        """Other systems that hold something about this person. Relay can't erase there."""
        employee = current_employment(s, person_id)
        if employee is None or not employee.employee_code:
            return []
        return ["Company directory", "Access cards", "Payroll", "Provident fund"]

    def plan_erasure(self, data_request_id: str, now: str) -> dict[str, Any]:
        """What an erasure would delete and keep today. Changes nothing."""
        with self.sessions() as s:
            row = self._request(s, data_request_id)
            going, staying = self._sort_for_erasure(
                s, row.person_id, datetime.fromisoformat(now).date()
            )
            return {
                "would_erase": ", ".join(sorted(d.category.value.replace("_", " ") for d in going))
                or "Nothing today: the retention rules still need all of it",
                "would_keep": "; ".join(f"{x['what']} ({x['why']})" for x in staying) or "Nothing",
            }

    def carry_out_erasure(self, data_request_id: str, now: str) -> dict[str, Any]:
        """Delete what the retention rules allow, and list what is kept and why (idempotent).

        The audit log is never touched: it holds no personal values and must stay whole.
        """
        with self.sessions.begin() as s:
            row = self._request(s, data_request_id)
            person_id = row.person_id
            going, staying = self._sort_for_erasure(
                s, person_id, datetime.fromisoformat(now).date()
            )
            erased = [f"Document: {d.category.value.replace('_', ' ')}" for d in going]
            ids = [str(d.id) for d in going]
            users = select(m.User.id).where(m.User.person_id == person_id)
            accounts = list(
                s.scalars(select(m.ChatAccount).where(m.ChatAccount.user_id.in_(users)))
            )
            for account in accounts:
                s.delete(account)
            if accounts:
                erased.append("Linked chat accounts")
            elsewhere = self._elsewhere(s, person_id)
            # Noted before the files go, so a retry after a crash still reports them.
            noted = list((row.result or {}).get("erased") or [])
            erased = [*noted, *(x for x in erased if x not in noted)]
            row.result = {"erased": erased}
        assert self.retention is not None
        if ids:
            self.retention.purge(ids)
        return {"erased": erased, "kept": staying, "elsewhere": elsewhere}

    # ------------------------------------------------------------ closing

    def finish_request(
        self,
        data_request_id: str,
        outcome: str,
        correction: Mapping[str, Any] | None = None,
        erasure: Mapping[str, Any] | None = None,
        by_hand: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record how the request really ended, and the message the person gets (idempotent)."""
        kept = list((erasure or {}).get("kept") or [])
        erased = list((erasure or {}).get("erased") or [])
        undone = (by_hand or {}).get("decision") == "not_done"
        if outcome == "exported":
            status = COMPLETED
            message = "Your copy of your data is ready. Open it in Relay, under Data requests."
        elif outcome == "approve":
            done = bool((correction or {}).get("applied"))
            status = COMPLETED if not undone else PARTLY if done else REJECTED
            what = (correction or {}).get("field") or "your record"
            message = f"We have corrected {str(what).lower()}."
            if undone:
                message = (
                    f"We have corrected {str(what).lower()} in Relay, but not in every other system."
                    if done
                    else "Your correction could not be made. HR will explain why."
                )
        elif outcome == "erase":
            status = PARTLY if kept or undone else COMPLETED
            message = f"We have erased: {', '.join(erased) or 'nothing yet'}."
            if kept:
                reasons = "; ".join(f"{x['what']} ({x['why']})" for x in kept)
                message += f" We still have to keep: {reasons}."
            if undone:
                message += " Some other company systems still hold data about you."
        elif outcome in ("reject", "refuse_retention"):
            status, message = REJECTED, OUTCOMES[outcome][1]
        else:
            raise PermanentError(f"unknown outcome {outcome}")
        with self.sessions.begin() as s:
            row = self._request(s, data_request_id)
            row.status = status
            row.result = {
                "outcome": outcome,
                "changed": [correction["field"]]
                if correction and correction.get("applied")
                else [],
                "erased": erased,
                "kept": kept,
                "other_systems_done": None if by_hand is None else not undone,
            }
        return {"status": status, "outcome": outcome, "message": message}
