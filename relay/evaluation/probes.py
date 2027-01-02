"""Independent looks at what a run was for: one probe per promised result (`outcomes` in a workflow).

A probe never trusts the run's own record. It compares what should be true, from the source that
decided it (the approved offer, the manager's decision, the person's request), with what the other
system or the employee record says now. Probes only read. Their sentences never hold a value.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.core.engine.ports import ComparesFields, ConnectorPort
from relay.core.engine.sealed import unseal
from relay.core.errors import RelayStepError
from relay.db import models as m
from relay.rules.joiner import missing_details, requirements
from relay.rules.retention import PURGED

log = logging.getLogger(__name__)
Found = Literal["holds", "differs", "unknown"]


@dataclass(frozen=True, slots=True)
class Finding:
    """What a probe found. `retry` means a system did not answer, so asking later may help."""

    found: Found
    why: str = ""
    retry: bool = False


@dataclass(frozen=True, slots=True)
class Lookup:
    """A question for another system, asked after the database transaction has ended."""

    uses: str
    payload: dict[str, Any]
    judge: Callable[[list[dict[str, Any]]], Finding]
    equals: Mapping[str, Any] | None = None  # compared inside the connector, never returned


Probe = Callable[[Session, m.WorkflowRun], "Finding | Lookup"]
HOLDS = Finding("holds")


def _employee(s: Session, run: m.WorkflowRun) -> m.Employee | None:
    return s.get(m.Employee, run.employee_id) if run.employee_id else None


def _left(employee: m.Employee) -> bool:
    return employee.state is m.EmployeeState.EXITED


_NO_EMPLOYEE = Finding("differs", "There is no employee record for this run.")
_LEFT_SINCE = Finding("unknown", "They have left since, so the systems no longer show it.")


# ---------------------------------------------------------------- joining


def _documents_and_consents(s: Session, run: m.WorkflowRun) -> Finding:
    employee = _employee(s, run)
    if employee is None:
        return _NO_EMPLOYEE
    needed = requirements()
    have = {
        d.category.value
        for d in s.scalars(select(m.Document).where(m.Document.person_id == employee.person_id))
    }
    given = set(
        s.scalars(
            select(m.Consent.purpose_id).where(
                m.Consent.person_id == employee.person_id, m.Consent.withdrawn_at.is_(None)
            )
        )
    )
    lacking = [v for k, v in needed["documents"].items() if k not in have]
    lacking += [v for k, v in needed["consents"].items() if k not in given]
    return Finding("differs", f"Not received: {', '.join(lacking)}.") if lacking else HOLDS


def _details_on_record(s: Session, run: m.WorkflowRun) -> Finding:
    employee = _employee(s, run)
    person = s.get(m.Person, employee.person_id) if employee else None
    if person is None:
        return _NO_EMPLOYEE
    missing = missing_details(person)
    return Finding("differs", f"Not on record: {', '.join(missing)}.") if missing else HOLDS


def _document_states(s: Session, run: m.WorkflowRun) -> Finding:
    """A document may only be called verified if something was read from it."""
    employee = _employee(s, run)
    if employee is None:
        return _NO_EMPLOYEE
    output = s.scalar(
        select(m.StepRun.output).where(
            m.StepRun.run_id == run.id, m.StepRun.step_id == "extract_documents"
        )
    )
    read = {k for k, fields in ((output or {}).get("fields") or {}).items() if fields}
    wrong = []
    for doc in s.scalars(select(m.Document).where(m.Document.person_id == employee.person_id)):
        seen = doc.validation or {}
        called_verified = seen.get("state", "verified" if seen.get("verified_at") else None)
        if called_verified == "verified" and doc.category.value not in read:
            wrong.append(doc.category.value.replace("_", " "))
    if wrong:
        kinds = ", ".join(sorted(set(wrong)))
        return Finding("differs", f"Marked as verified, but nothing was read from it: {kinds}.")
    return HOLDS


def _one_active(uses: str, what: str) -> Probe:
    def judge(items: list[dict[str, Any]]) -> Finding:
        active = [i for i in items if i.get("status") == "active"]
        if len(active) == 1:
            return HOLDS
        return Finding("differs", f"The system shows {len(active)} active {what}, not 1.")

    def probe(s: Session, run: m.WorkflowRun) -> Finding | Lookup:
        employee = _employee(s, run)
        if employee is None or not employee.employee_code:
            return _NO_EMPLOYEE
        if _left(employee):
            return _LEFT_SINCE
        return Lookup(uses, {"employee_code": employee.employee_code}, judge)

    return probe


def _payroll_matches_offer(s: Session, run: m.WorkflowRun) -> Finding | Lookup:
    """Payroll against the offer a person approved, not against what Relay sent."""
    found = _one_active("payroll.lookup", "payroll records")(s, run)
    if isinstance(found, Finding):
        return found
    employee = _employee(s, run)
    offer = s.get(m.Offer, employee.offer_id) if employee and employee.offer_id else None
    if offer is None:
        return Finding("unknown", "There is no approved offer on record to compare with.")
    return Lookup(found.uses, found.payload, found.judge, {"ctc_inr": int(offer.ctc["annual_inr"])})


def _employee_in(state: m.EmployeeState) -> Probe:
    def probe(s: Session, run: m.WorkflowRun) -> Finding:
        employee = _employee(s, run)
        if employee is None:
            return _NO_EMPLOYEE
        if employee.state is state:
            return HOLDS
        if _left(employee):
            return _LEFT_SINCE
        return Finding("differs", f"The employee record says {employee.state.value}.")

    return probe


# ---------------------------------------------------------------- leaving


def _none_but(uses: str, allowed: str, why: str) -> Probe:
    """Nothing is left in any state but `allowed`. Also right when there is no record at all."""

    def judge(items: list[dict[str, Any]]) -> Finding:
        return HOLDS if all(i.get("status") == allowed for i in items) else Finding("differs", why)

    def probe(s: Session, run: m.WorkflowRun) -> Finding | Lookup:
        employee = _employee(s, run)
        if employee is None or not employee.employee_code:
            return _NO_EMPLOYEE
        return Lookup(uses, {"employee_code": employee.employee_code}, judge)

    return probe


# ---------------------------------------------------------------- decisions


def _decided(s: Session, run: m.WorkflowRun, action: str) -> Mapping[str, Any]:
    """The last decision a person made on `action` in this run."""
    decision = s.scalar(
        select(m.HumanTask.decision)
        .where(
            m.HumanTask.run_id == run.id,
            m.HumanTask.action == action,
            m.HumanTask.status == m.HumanTaskStatus.DECIDED,
        )
        .order_by(m.HumanTask.decided_at.desc())
        .limit(1)
    )
    return decision or {}


def _probation_recorded(s: Session, run: m.WorkflowRun) -> Finding:
    employee = _employee(s, run)
    if employee is None:
        return _NO_EMPLOYEE
    if _left(employee):
        return Finding("holds", "They have left, so there is nothing to record.")
    decision = _decided(s, run, "employment.probation.confirm")
    option, output = decision.get("option"), decision.get("output") or {}
    if option == "confirm":
        if employee.probation_confirmed_on is not None:
            return HOLDS
        return Finding("differs", "The manager confirmed, but the record does not say so.")
    if option == "extend":
        end = employee.probation_end.isoformat() if employee.probation_end else None
        if end is not None and end >= str(output.get("extend_until") or "9999"):
            return HOLDS
        return Finding("differs", "The manager extended, but the record has no new end date.")
    return Finding("differs", "There is no final decision from the manager.")


def _data_request_done(s: Session, run: m.WorkflowRun) -> Finding:
    """The person's record against what was decided about it."""
    ref = (run.context.get("trigger") or {}).get("data_request_id")
    row = s.get(m.DataRequest, ref) if ref else None
    if row is None:
        return Finding("differs", "The request is not on record.")
    result = row.result or {}
    by_hand = _decided(s, run, "data_request.finish")
    if row.type is m.DataRequestType.CORRECTION:
        decision = _decided(s, run, "data_request.correction.decide")
        if decision.get("option") != "approve":
            return HOLDS
        output = decision.get("output") or {}
        field = output.get("field") or row.field
        wanted = unseal(output.get("new_value")) or row.new_value
        person = s.get(m.Person, row.person_id)
        if field and wanted:
            if getattr(person, field, None) != wanted:
                return Finding(
                    "differs", "It was approved, but the record still has another value."
                )
        elif by_hand.get("option") != "done" and row.status == "completed":
            return Finding("differs", "It was approved, but nothing shows that it was made.")
    if row.type is m.DataRequestType.ERASURE:
        decision = _decided(s, run, "data_request.erasure.decide")
        if decision.get("option") != "erase":
            return HOLDS
        kept = result.get("kept")
        if kept is None:
            return Finding("differs", "It was approved, but nothing shows what was erased.")
        left = s.scalars(
            select(m.Document.category).where(
                m.Document.person_id == row.person_id, m.Document.storage_ref != PURGED
            )
        ).all()
        explained = " ".join(str(k.get("what", "")) for k in kept)
        if any(category.value.replace("_", " ") not in explained for category in left):
            return Finding("differs", "A document is still there, and nothing says why.")
        if kept and row.status == "completed":
            return Finding("differs", "It is called complete, although some data was kept.")
    if by_hand.get("option") == "not_done" and row.status == "completed":
        return Finding("differs", "It is called complete, although part of it was not done.")
    return HOLDS


PROBES: dict[str, Probe] = {
    "documents_and_consents": _documents_and_consents,
    "details_on_record": _details_on_record,
    "document_states": _document_states,
    "one_active_account": _one_active("directory.lookup", "accounts"),
    "one_active_laptop": _one_active("assets.lookup_by_reference", "laptops"),
    "one_active_card": _one_active("access.lookup", "cards"),
    "payroll_matches_offer": _payroll_matches_offer,
    "pf_registered": _one_active("statutory.lookup", "registrations"),
    "employee_active": _employee_in(m.EmployeeState.ACTIVE),
    "no_working_account": _none_but(
        "directory.lookup", "disabled", "The directory still shows a working account."
    ),
    "no_working_card": _none_but(
        "access.lookup", "revoked", "The access system still shows a working card."
    ),
    "no_laptop_out": _none_but(
        "assets.lookup_by_reference",
        "recovered",
        "The asset system still shows a laptop with them.",
    ),
    "payroll_exiting": _none_but(
        "payroll.lookup", "exiting", "Payroll still shows them as staying."
    ),
    "employee_exited": _employee_in(m.EmployeeState.EXITED),
    "probation_recorded": _probation_recorded,
    "data_request_done": _data_request_done,
}


def ask(question: Lookup, connectors: Mapping[str, ConnectorPort], ref: str) -> Finding:
    """Put a lookup to the other system. No answer is `unknown`, never a pass."""
    name, _, op = question.uses.partition(".")
    connector = connectors.get(name)
    if connector is None:
        return Finding("unknown", "That system is not connected.")
    try:
        answer = asyncio.run(
            connector.call(op, dict(question.payload), idempotency_key=f"evaluate-{ref}-{name}")
        )
        finding = question.judge(list(answer.response.get("items") or []))
        if finding.found == "holds" and question.equals:
            same = asyncio.run(
                cast(ComparesFields, connector).matches(
                    op, dict(question.payload), dict(question.equals)
                )
            )
            if not same or not all(same.values()):
                return Finding("differs", "The pay there is not the pay that was approved.")
        return finding
    except RelayStepError:
        return Finding("unknown", "The system did not answer.", retry=True)
    except Exception:
        log.exception("a probe of %s could not be made", question.uses)
        return Finding("unknown", "The system could not be read.")
