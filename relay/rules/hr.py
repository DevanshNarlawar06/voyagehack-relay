"""HR rule functions for onboarding (PRD 5.1 steps 1, 6, 7, 14, 18).

Rules are deterministic code, never prompts (PRD 6.8). The ones that write the system of record
open their own transaction and are idempotent, keyed by the candidate or employee, so a step that
is retried after a crash finds its earlier write instead of repeating it.
"""

from __future__ import annotations

import os
import re
import uuid
from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from relay.core.engine.sealed import is_sealed, seal_value, unseal
from relay.core.errors import ConflictError, PermanentError
from relay.db import models as m
from relay.rules.joiner import check_submission, latest_documents, missing_details
from relay.skills.document_extractor import open_sealed

BUDDY_MIN_TENURE_DAYS = 183  # "tenure > 6 months" (PRD 5.1 step 14)
CODE_PREFIX = "TBO"
CORPORATE_DOMAIN = "tbo.test"
CONSENT_NOTICE = "dpdp_onboarding_v1"
WEB_URL = os.environ.get("RELAY_WEB_URL", "http://localhost:3000")


def _norm(name: str) -> str:
    return " ".join(name.casefold().split())


def _today(now: str) -> date:
    return datetime.fromisoformat(now).date()


def _work_email(full_name: str, code: str) -> str:
    """first.last.code@domain. A one-word name, or one in another script, uses what there is."""
    words = [re.sub(r"[^a-z0-9]", "", word) for word in full_name.lower().split()]
    words = [word for word in words if word]
    return ".".join([*dict.fromkeys(words[:1] + words[-1:]), code.lower()]) + f"@{CORPORATE_DOMAIN}"


class HrRules:
    """Rule functions bound to a session factory. `functions()` is what the engine registers."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        """Bind the database."""
        self.sessions = sessions

    def functions(self) -> dict[str, Any]:
        """Name -> function, as workflows reference them in `uses`."""
        return {
            "rules.hr.create_prehire": self.create_prehire,
            "rules.hr.issue_upload_link": self.issue_upload_link,
            "rules.hr.collect_documents": self.collect_documents,
            "rules.hr.cross_check_identity": self.cross_check_identity,
            "rules.hr.record_verification": self.record_verification,
            "rules.hr.allocate_employee_code": self.allocate_employee_code,
            "rules.hr.assign_buddy": self.assign_buddy,
            "rules.hr.readiness_gate": self.readiness_gate,
            "rules.hr.check_submission": check_submission,
            "rules.hr.check_approved_pay": self.check_approved_pay,
            "rules.hr.issue_acknowledgement_link": self.issue_acknowledgement_link,
            "rules.hr.apply_probation": self.apply_probation,
        }

    # ------------------------------------------------------------ step 1

    @staticmethod
    def _employment_for(s: Session, offer: m.Offer, person: m.Person) -> m.Employee | None:
        """The employment this offer already has, or None if it needs a new record.

        Someone who left and comes back gets a new record. Someone who still has an open one can't
        be onboarded a second time by accident: a person has to look.
        """
        emp = s.scalar(select(m.Employee).where(m.Employee.offer_id == offer.id))
        if emp is not None:
            return emp
        current = s.scalars(
            select(m.Employee)
            .where(m.Employee.person_id == person.id, m.Employee.state != m.EmployeeState.EXITED)
            .with_for_update()
        ).first()
        if current is None:
            return None
        unfinished = current.state in (m.EmployeeState.PRE_HIRE, m.EmployeeState.ONBOARDING)
        if unfinished and current.offer_id is None:  # from before records were tied to an offer
            return current
        raise ConflictError(
            "This person already has an open employment record", fields=["employment"]
        )

    def create_prehire(
        self,
        candidate_ref: str,
        manager_code: str | None = None,
        decision_task_id: str | None = None,
    ) -> dict[str, Any]:
        """Create the employee in `pre_hire` from the candidate and the approved offer.

        `decision_task_id` is the approval the run was started with. It must be for this candidate.

        The approved CTC is copied verbatim into `employees.ctc_approved` and into the run as a
        sealed value, so payroll uses exactly what was approved (PRD 5.1 step 12).
        """
        with self.sessions.begin() as s:
            cand = s.scalar(select(m.Candidate).where(m.Candidate.external_ref == candidate_ref))
            if cand is None or cand.offer_id is None:
                raise PermanentError(f"no candidate with an offer: {candidate_ref}")
            offer = s.get(m.Offer, cand.offer_id, with_for_update=True)
            person = s.get(m.Person, cand.person_id)
            assert offer is not None and person is not None
            task = s.get(m.HumanTask, uuid.UUID(decision_task_id)) if decision_task_id else None
            about = (task.context_packet or {}).get("candidate_ref") if task else None
            if about is not None and about != candidate_ref:
                raise PermanentError("the approval this run was started with is for another offer")
            manager = (
                s.scalar(select(m.Employee).where(m.Employee.employee_code == manager_code))
                if manager_code
                else None
            )
            emp = self._employment_for(s, offer, person)
            if emp is not None:
                emp.offer_id = offer.id
            else:
                emp = m.Employee(
                    person_id=person.id,
                    offer_id=offer.id,
                    state=m.EmployeeState.PRE_HIRE,
                    grade=offer.grade,
                    role_title=offer.role_title,
                    department=offer.department,
                    location=offer.location,
                    joining_date=offer.joining_date,
                    manager_id=manager.id if manager else None,
                    ctc_approved=offer.ctc,
                )
                s.add(emp)
                s.flush()
                s.add(
                    m.LifecycleEvent(employee_id=emp.id, event_type="pre_hire.created", payload={})
                )
            manager_person = s.get(m.Person, manager.person_id) if manager else None
            manager_user = (
                s.scalar(select(m.User).where(m.User.person_id == manager.person_id))
                if manager
                else None
            )
            return {
                "employee_id": str(emp.id),
                "full_name": person.full_name,
                "personal_email": person.email,
                "grade": offer.grade,
                "role_title": offer.role_title,
                "department": offer.department,
                "location": offer.location,
                "joining_date": offer.joining_date.isoformat(),
                "manager_name": manager_person.full_name if manager_person else None,
                "manager_email": manager_person.email if manager_person else None,
                "manager_user_id": str(manager_user.id) if manager_user else None,
                "ctc": seal_value(int(offer.ctc["annual_inr"])),
                "ctc_matches_offer": self._same_pay(emp.ctc_approved, offer.ctc),
            }

    @staticmethod
    def _same_pay(recorded: Any, offered: Any) -> bool:
        """Whether the employee's pay is exactly the pay in the offer."""
        if not isinstance(recorded, Mapping) or not isinstance(offered, Mapping):
            return False
        pay = recorded.get("annual_inr")
        return pay is not None and pay == offered.get("annual_inr")

    def check_approved_pay(self, employee_id: str) -> dict[str, Any]:
        """Read the pay again from the offer, just before payroll is set up.

        The offer is what a person approved; the employee record is a copy. Payroll gets the
        offer's amount, and the policy refuses the step if the copy has come to differ.
        """
        with self.sessions() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            offer = s.get(m.Offer, emp.offer_id) if emp and emp.offer_id else None
            if emp is None or offer is None:
                raise PermanentError("there is no approved offer to take the pay from")
            return {
                "ctc": seal_value(int(offer.ctc["annual_inr"])),
                "matches": self._same_pay(emp.ctc_approved, offer.ctc),
            }

    # ------------------------------------------------------------ step 3 (input)

    def issue_acknowledgement_link(self, employee_id: str, run_id: str, now: str) -> dict[str, Any]:
        """A fresh link and message asking the joiner to read and accept the policies."""
        from relay.api.uploads import LINK_LIFETIME, issue_link

        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            person = s.get(m.Person, emp.person_id) if emp else None
            if emp is None or person is None:
                raise PermanentError(f"no employee {employee_id}")
            token = issue_link(s, emp.person_id, uuid.UUID(run_id), datetime.fromisoformat(now))
            hours = int(LINK_LIFETIME.total_seconds() // 3600)
            message = (
                f"{person.full_name}, one last step before your first day. Please read and accept "
                f"TBO's policies within {hours} hours: {WEB_URL}/upload?token={token}"
            )
            return {"token": seal_value(token), "message": seal_value(message)}

    def issue_upload_link(
        self,
        employee_id: str,
        run_id: str,
        now: str,
        asked_again: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A signed, one-time upload link for the joiner, and the invitation that carries it.

        `asked_again` says what was missing or wrong last time, so the message can say so.

        Both are sealed: the token is a credential, so ctx never holds it in plain text. The
        notify connector opens the message only for the outgoing call.
        """
        from relay.api.uploads import LINK_LIFETIME, issue_link

        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            person = s.get(m.Person, emp.person_id)
            assert person is not None
            token = issue_link(s, emp.person_id, uuid.UUID(run_id), datetime.fromisoformat(now))
            url = f"{WEB_URL}/upload?token={token}"
            hours = int(LINK_LIFETIME.total_seconds() // 3600)
            message = (
                f"Welcome to TBO, {person.full_name}. Please upload your PAN, Aadhaar and a bank "
                f"proof here within {hours} hours: {url} . Notice {CONSENT_NOTICE}: we use these "
                "documents only to verify your identity (onboarding_verification) and to pay your "
                "salary (payroll_setup). To withdraw consent, contact HR."
            )
            if asked_again is not None:
                needed = ", ".join(str(x) for x in asked_again.get("missing") or [])
                message = (
                    f"{person.full_name}, we need something more from you to finish your "
                    f"onboarding{': ' + needed if needed else ''}. Please use this link within "
                    f"{hours} hours: {url}"
                )
            return {"token": seal_value(token), "message": seal_value(message)}

    # ------------------------------------------------------------ step 5 (input)

    def collect_documents(self, documents: Any) -> dict[str, Any]:
        """Gather what the joiner uploaded into one sealed bundle for `document_extractor`.

        The upload page stores each file's text-layer sidecar encrypted in `documents.extracted`
        and reports `[{id, category}]`; those rows are read here. An already sealed list is
        passed through. The bundle stays sealed in ctx (PRD 10.1).
        """
        if is_sealed(documents):
            return {"documents": documents, "count": None, "submitted_joining_date": None}
        bundle: list[dict[str, Any]] = []
        joining: str | None = None
        with self.sessions() as s:
            for ref in latest_documents(documents):
                row = s.get(m.Document, uuid.UUID(str(ref["id"])))
                if row is None:
                    raise PermanentError(f"no uploaded document {ref['id']}")
                sidecar = dict(row.extracted or {})
                # The signed acceptance form states the joining date the joiner agreed to.
                joining = str(sidecar.pop("joining_date", "")) or joining
                confidence = float(sidecar.pop("ocr_confidence", 1.0))
                if row.category is m.DocumentCategory.OTHER:
                    continue
                bundle.append(
                    {
                        "category": row.category.value,
                        "fields": sidecar,
                        "ocr_confidence": confidence,
                    }
                )
        return {
            "documents": seal_value(bundle),
            "count": len(bundle),
            "submitted_joining_date": joining,
        }

    # ------------------------------------------------------------ step 6

    def cross_check_identity(
        self,
        employee_id: str,
        sealed: Mapping[str, str],
        submitted_joining_date: str | None = None,
        accepted: Mapping[str, Any] | None = None,
        require_details: bool = False,
    ) -> dict[str, Any]:
        """Name, DOB and joining date across the documents, the record and the offer.

        A mismatch raises ConflictError, which opens a `conflict` task for HR with the fields that
        disagree and, sealed, the two values of each. Nothing raw is returned in the open.
        `accepted` is a person's decision to go on: the fields that differ, and any details they
        typed in from the documents (sealed). What they accepted is then written to the record.
        `require_details` stops if the record still lacks something it needs.
        """
        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            person = s.get(m.Person, emp.person_id)
            assert person is not None
            docs = {category: open_sealed(blob) for category, blob in sealed.items()}
            mismatches = self._mismatches(docs, person, emp, submitted_joining_date)
            if set(mismatches) - set((accepted or {}).get("fields") or []):
                raise ConflictError(
                    "Documents disagree with the record or the offer",
                    fields=sorted(mismatches),
                    data={"sealed_facts": {k: seal_value(v) for x in mismatches.values() for k, v in x.items()}},
                )  # fmt: skip
            self._save_details(person, docs, unseal((accepted or {}).get("details")) or {})
            missing = missing_details(person)
            if missing and require_details:
                # Keep what was readable, so the next attempt needs only the rest.
                s.commit()
                raise PermanentError(
                    "Some details are not on record yet: " + ", ".join(missing),
                    data={
                        "missing": missing,
                        "allowed": ["ask_again", "override", "record_exception", "fail"],
                    },
                )
            entered = bool((accepted or {}).get("details"))
            return {
                "verified": not mismatches and not entered,
                "accepted_fields": sorted(mismatches),
                "entered_by_person": entered,
                "checked": sorted(k for k, fields in docs.items() if fields),
                "missing": missing,
            }

    @staticmethod
    def _mismatches(
        docs: Mapping[str, Mapping[str, str]],
        person: m.Person,
        emp: m.Employee,
        submitted_joining_date: str | None,
    ) -> dict[str, dict[str, str]]:
        """Each field that disagrees, with its values labelled by where they come from."""
        found: dict[str, dict[str, str]] = {}
        labels = {"pan": "PAN card", "aadhaar": "Aadhaar card", "bank_proof": "bank proof"}
        for category, fields in docs.items():
            if "name" in fields and _norm(fields["name"]) != _norm(person.full_name):
                found[f"{category}.name"] = {
                    f"Name on {labels.get(category, category)}": fields["name"],
                    "Name on our record": person.full_name,
                }
        dobs = {
            f"Date of birth on {labels.get(category, category)}": fields["dob"]
            for category, fields in docs.items()
            if fields.get("dob")
        }
        if person.dob:
            dobs["Date of birth on our record"] = person.dob
        if len(set(dobs.values())) > 1:
            found["dob"] = dobs
        pan = docs.get("pan", {}).get("pan")
        initial = person.full_name.split()[-1][:1].upper()
        # The fifth letter stands for the surname. It can't be compared with another alphabet.
        if pan and initial.isascii() and pan[4:5] != initial:
            found["pan.surname_initial"] = {
                "Fifth letter on PAN card": pan[4:5],
                "Fifth letter on our record (surname)": initial,
            }
        if (
            submitted_joining_date
            and emp.joining_date
            and date.fromisoformat(submitted_joining_date) != emp.joining_date
        ):
            found["joining_date"] = {
                "Joining date on acceptance form": submitted_joining_date,
                "Joining date on the offer": emp.joining_date.isoformat(),
            }
        return found

    @staticmethod
    def _save_details(
        person: m.Person, docs: Mapping[str, Mapping[str, str]], entered: Mapping[str, str]
    ) -> None:
        """Write what the documents say, or what a person read from them, to the record.

        The date of birth on record wins over a document's, as a person has to change that one.
        """
        pan, bank = docs.get("pan", {}), docs.get("bank_proof", {})
        aadhaar = re.sub(r"\D", "", docs.get("aadhaar", {}).get("aadhaar", ""))
        person.pan = entered.get("pan") or pan.get("pan") or person.pan
        person.bank_account = (
            entered.get("bank_account") or bank.get("account") or person.bank_account
        )
        person.ifsc = entered.get("ifsc") or bank.get("ifsc") or person.ifsc
        person.aadhaar_last4 = entered.get("aadhaar_last4") or aadhaar[-4:] or person.aadhaar_last4
        read = pan.get("dob") or docs.get("aadhaar", {}).get("dob")
        person.dob = entered.get("dob") or person.dob or read

    def record_verification(
        self,
        employee_id: str,
        documents: Any,
        now: str,
        identity: Mapping[str, Any] | None = None,
        extraction_accepted: bool = False,
    ) -> dict[str, Any]:
        """Record what became of each document in its `validation`; retention counts from the date.

        `verified`: read, and it agrees with the record. `accepted`: a person went on although it
        differs, was hard to read or was typed in by hand. `unread`: nothing could be read and
        nobody vouched for it, so it gets no date. The signed acceptance form (`other`) and the
        photo are not checked. A document that has a date keeps it, so a retry never extends
        retention. Runs started before `identity` existed keep the old meaning.
        """
        if is_sealed(documents):
            return {"recorded": 0}
        states: dict[str, str] = {}
        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            recorded = 0
            for ref in latest_documents(documents):
                row = s.get(m.Document, uuid.UUID(str(ref["id"])))
                if row is None or row.person_id != emp.person_id:
                    raise PermanentError(f"no document {ref['id']} for employee {employee_id}")
                validation = dict(row.validation or {})
                if row.category is m.DocumentCategory.OTHER:
                    continue
                if identity is not None and row.category is m.DocumentCategory.PHOTO:
                    continue
                state = self._document_state(row.category.value, identity, extraction_accepted)
                states[row.category.value] = state
                if validation.get("verified_at") or validation.get("accepted_at"):
                    continue
                dated = {"verified": "verified_at", "accepted": "accepted_at"}.get(state)
                row.validation = {
                    **validation,
                    **({"state": state} if identity is not None else {}),
                    **({dated: now} if dated else {}),
                }
                recorded += bool(dated)
        return {"recorded": recorded, **({"documents": states} if identity is not None else {})}

    @staticmethod
    def _document_state(
        category: str, identity: Mapping[str, Any] | None, extraction_accepted: bool
    ) -> str:
        if identity is None:
            return "verified"
        if category not in (identity.get("checked") or []):
            return "accepted" if identity.get("entered_by_person") else "unread"
        clean = identity.get("verified") and not extraction_accepted
        return "verified" if clean else "accepted"

    # ------------------------------------------------------------ step 7

    def allocate_employee_code(self, employee_id: str) -> dict[str, Any]:
        """Allocate the next employee code and move to `onboarding`. Repeat calls return the same."""
        with self.sessions.begin() as s:
            # Serialise allocation so two workers never hand out the same number.
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext('relay.employee_code'))"))
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            person = s.get(m.Person, emp.person_id)
            assert person is not None
            if emp.employee_code is None:
                codes = s.scalars(
                    select(m.Employee.employee_code).where(
                        m.Employee.employee_code.like(f"{CODE_PREFIX}%")
                    )
                )
                numbers = [int(c[len(CODE_PREFIX) :]) for c in codes if c and c[3:].isdigit()]
                emp.employee_code = f"{CODE_PREFIX}{max(numbers, default=999) + 1}"
                emp.state = m.EmployeeState.ONBOARDING
                s.add(
                    m.LifecycleEvent(
                        employee_id=emp.id,
                        event_type="employee_code.allocated",
                        payload={"employee_code": emp.employee_code},
                    )
                )
            code = emp.employee_code
            return {"employee_code": code, "work_email": _work_email(person.full_name, code)}

    # ------------------------------------------------------------ step 14

    def assign_buddy(self, employee_id: str, now: str) -> dict[str, Any]:
        """Same department, tenure over six months, lowest current buddy load (ties: oldest code)."""
        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            existing = s.scalar(
                select(m.LifecycleEvent).where(
                    m.LifecycleEvent.employee_id == emp.id,
                    m.LifecycleEvent.event_type == "buddy.assigned",
                )
            )
            if existing is not None:
                buddy_id = existing.payload.get("buddy_employee_id")
                buddy = s.get(m.Employee, uuid.UUID(buddy_id)) if buddy_id else None
            else:
                cutoff = _today(now) - timedelta(days=BUDDY_MIN_TENURE_DAYS)
                pool = list(
                    s.scalars(
                        select(m.Employee).where(
                            m.Employee.department == emp.department,
                            m.Employee.state == m.EmployeeState.ACTIVE,
                            m.Employee.joining_date <= cutoff,
                            m.Employee.id != emp.id,
                        )
                    )
                )
                loads = Counter(
                    str(payload.get("buddy_employee_id"))
                    for payload in s.scalars(
                        select(m.LifecycleEvent.payload).where(
                            m.LifecycleEvent.event_type == "buddy.assigned"
                        )
                    )
                )
                pool.sort(key=lambda e: (loads.get(str(e.id), 0), e.employee_code or ""))
                buddy = pool[0] if pool else None
                s.add(
                    m.LifecycleEvent(
                        employee_id=emp.id,
                        event_type="buddy.assigned",
                        payload={"buddy_employee_id": str(buddy.id) if buddy else None},
                    )
                )
            person = s.get(m.Person, buddy.person_id) if buddy else None
            return {
                "buddy_employee_id": str(buddy.id) if buddy else None,
                "buddy_name": person.full_name if person else None,
                "buddy_email": person.email if person else None,
            }

    # ------------------------------------------------------------ step 18

    def readiness_gate(self, employee_id: str, probation_end: str) -> dict[str, Any]:
        """Every provisioning step has succeeded (the workflow's `needs` guarantee it): go active."""
        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id))
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            if emp.state is not m.EmployeeState.ACTIVE:
                emp.state = m.EmployeeState.ACTIVE
                emp.probation_end = date.fromisoformat(probation_end)
                s.add(m.LifecycleEvent(employee_id=emp.id, event_type="activated", payload={}))
            return {"state": emp.state.value}

    # ------------------------------------------------------------ step 19

    def apply_probation(
        self, employee_id: str, decision: str, now: str, extend_until: str | None = None
    ) -> dict[str, Any]:
        """Write the manager's probation decision to the record (idempotent).

        Someone who has left is not confirmed or extended: the result says so instead.
        """
        with self.sessions.begin() as s:
            emp = s.get(m.Employee, uuid.UUID(employee_id), with_for_update=True)
            if emp is None:
                raise PermanentError(f"no employee {employee_id}")
            person = s.get(m.Person, emp.person_id)
            assert person is not None
            result: dict[str, Any] = {"email": person.email, "extended_to": None}
            if emp.state is m.EmployeeState.EXITED:
                return {**result, "applied": "none", "message": "The employee has left."}
            if decision == "confirm":
                if emp.probation_confirmed_on is None:
                    emp.probation_confirmed_on = _today(now)
                    s.add(
                        m.LifecycleEvent(
                            employee_id=emp.id, event_type="probation.confirmed", payload={}
                        )
                    )
                message = f"{person.full_name}, your probation is complete and you are confirmed."
                return {**result, "applied": "confirmed", "message": message}
            if decision != "extend" or not extend_until:
                raise PermanentError(f"no way to apply the probation decision {decision!r}")
            until = date.fromisoformat(extend_until)
            if emp.probation_end != until:
                if until <= _today(now):
                    raise PermanentError("the new probation end date has to be in the future")
                before = emp.probation_end
                emp.probation_end = until
                s.add(
                    m.LifecycleEvent(
                        employee_id=emp.id,
                        event_type="probation.extended",
                        payload={
                            "from": before.isoformat() if before else None,
                            "to": extend_until,
                        },
                    )
                )
            message = f"{person.full_name}, your probation now ends on {extend_until}."
            return {**result, "applied": "extended", "extended_to": extend_until,
                    "message": message}  # fmt: skip
