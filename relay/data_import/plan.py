"""Check every row and work out what an import would do. Nothing is written here."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relay.data_import import values as v
from relay.data_import.columns import Table, missing, specs
from relay.data_import.tables import RESUME_TYPES, Upload
from relay.db import models as m
from relay.hiring.text import UnreadableResume, clean, pdf_text

MAX_APPLICANTS = 100  # each one starts a hiring workflow
LEAVE: tuple[str, ...] = ("earned", "casual", "sick")
Level = Literal["skipped", "note"]
T = TypeVar("T")


@dataclass(frozen=True)
class Issue:
    """Something HR should know about a row. `skipped` rows are not imported."""

    source: str
    row: int | None
    who: str
    level: Level
    message: str


@dataclass
class EmployeeRow:
    """An employee ready to save."""

    code: str
    person: dict[str, Any]
    work: dict[str, Any]
    manager: str = ""  # as written; `manager_code` is who it turned out to be
    manager_code: str | None = None
    source: str = ""
    row: int = 0


@dataclass
class HireRow:
    """A new hire ready to go to the offer approver."""

    name: str
    email: str
    role_title: str
    grade: str
    manager_code: str
    joining_date: date
    annual_pay: int


@dataclass
class ApplicantRow:
    """An applicant ready to enter hiring."""

    name: str
    email: str
    job_ref: str
    resume: str


@dataclass
class Counts:
    """How the rows of one table divide up."""

    new: int = 0
    already: int = 0
    skipped: int = 0


@dataclass
class Plan:
    """What an import would do."""

    employees: list[EmployeeRow] = field(default_factory=list)
    leave: dict[str, dict[str, Decimal]] = field(default_factory=dict)  # by employee code
    hires: list[HireRow] = field(default_factory=list)
    applicants: list[ApplicantRow] = field(default_factory=list)
    sign_ins: list[str] = field(default_factory=list)  # codes of managers who get a sign-in
    issues: list[Issue] = field(default_factory=list)
    counts: dict[str, Counts] = field(default_factory=lambda: defaultdict(Counts))

    @property
    def has_work(self) -> bool:
        """Whether importing would change anything."""
        return bool(self.employees or self.leave or self.hires or self.applicants)


class _Skip(Exception):
    """This row cannot be imported. The message is safe to show."""


class _Row:
    """One row, with helpers that note what had to be left out."""

    def __init__(self, plan: Plan, table: Table, number: int, cells: dict[str, str]) -> None:
        self.plan, self.source, self.number, self.cells = plan, table.source, number, cells
        assert table.kind is not None
        self.fields = specs()[table.kind].fields
        parts = [cells.get(k, "") for k in ("first_name", "middle_name", "last_name")]
        self.name = (cells.get("full_name") or " ".join(p for p in parts if p))[:200]

    @property
    def who(self) -> str:
        return self.name or self.cells.get("employee_code", "")[:32] or f"Row {self.number}"

    def issue(self, level: Level, message: str) -> None:
        self.plan.issues.append(Issue(self.source, self.number, self.who, level, message))

    def text(self, name: str, longest: int = 100) -> str | None:
        return self.cells.get(name, "")[:longest] or None

    def need(self, name: str, longest: int = 100) -> str:
        value = self.name if name == "full_name" else self.text(name, longest)
        if not value:
            raise _Skip(f"{self.fields[name].label} is empty.")
        return value

    def must(self, name: str, read: Callable[[str], T]) -> T:
        try:
            return read(self.need(name))
        except v.BadValue as exc:
            raise _Skip(f"{self.fields[name].label} {exc}.") from None

    def maybe(self, name: str, read: Callable[[str], T]) -> T | None:
        """A value that can be left out: a bad one is noted and the row still goes in."""
        cell = self.cells.get(name)
        if not cell:
            return None
        try:
            return read(cell)
        except v.BadValue as exc:
            self.issue("note", f"{self.fields[name].label} {exc}, so it is left out.")
            return None

    def email(self) -> str:
        email = self.need("email", 320).lower()
        if not v.EMAIL.match(email):
            raise _Skip(f"{self.fields['email'].label} does not look right.")
        return email


class _Planner:
    def __init__(self, session: Session, upload: Upload, today: date, agreed: bool) -> None:
        self.session, self.upload, self.today, self.agreed = session, upload, today, agreed
        self.plan = Plan()
        self.emails: dict[str, str] = {}  # email -> employee code, in Relay or this import
        self.states: dict[str, m.EmployeeState] = {}
        self.names: dict[str, set[str]] = defaultdict(set)  # lower-case name -> codes
        rows = session.execute(
            select(
                m.Employee.employee_code, m.Employee.state, m.Person.full_name, m.Person.email
            ).join(m.Person, m.Person.id == m.Employee.person_id)
        ).all()
        self.existing = {code for code, *_ in rows if code}
        for code, state, name, email in rows:
            if code:
                self._remember(code, state, name, email)
        self.bosses = {
            code
            for code, roles in session.execute(
                select(m.Employee.employee_code, m.User.roles)
                .join(m.User, m.User.person_id == m.Employee.person_id)
                .where(m.Employee.state == m.EmployeeState.ACTIVE)
            )
            if "manager" in roles
        }
        # Employees whose leave Relay already tracks. Their balance is never overwritten.
        self.has_leave = set(
            session.scalars(
                select(m.Employee.employee_code)
                .join(m.LeaveEntry, m.LeaveEntry.employee_id == m.Employee.id)
                .where(m.Employee.employee_code.is_not(None))
                .distinct()
            )
        )
        self.user_emails = {e.lower() for e in session.scalars(select(m.User.email))}

    def _remember(self, code: str, state: m.EmployeeState, name: str, email: str | None) -> None:
        self.states[code] = state
        self.names[name.casefold()].add(code)
        if email:
            self.emails.setdefault(email.lower(), code)

    def each(self, table: Table, handle: Callable[[_Row], bool]) -> None:
        """Run `handle` per row. It returns True for something new, False for already there."""
        counts = self.plan.counts[table.source]
        for number, cells in table.rows:
            if not cells:
                continue
            row = _Row(self.plan, table, number, cells)
            try:
                if handle(row):
                    counts.new += 1
                else:
                    counts.already += 1
            except _Skip as exc:
                row.issue("skipped", str(exc))
                counts.skipped += 1

    def dates(self, table: Table) -> Callable[[str], Callable[[str], date]]:
        """A date reader per column: day first or month first is decided by the whole column."""
        names = {"joining_date", "probation_end", "last_working_day", "dob"} & set(table.columns)
        cells = {n: [c[n] for _, c in table.rows if n in c] for n in names}
        months = {n: v.month_first(found) for n, found in cells.items()}
        for name in sorted(names, key=str):
            if v.unclear_dates(cells[name]):
                assert table.kind is not None
                label = specs()[table.kind].fields[str(name)].label
                text = f"{label} is read with the day first, so 05/04/2026 is 5 April 2026."
                self.plan.issues.append(Issue(table.source, None, "Whole file", "note", text))
        return lambda name: lambda cell: v.read_date(cell, month_is_first=months.get(name, False))

    # ------------------------------------------------------------ employees

    def employees(self, table: Table) -> None:
        as_date = self.dates(table)
        seen: set[str] = set()

        def handle(row: _Row) -> bool:
            code = row.need("employee_code", 33)
            if len(code) > 32:
                raise _Skip("Employee code is longer than 32 characters.")
            name = row.need("full_name")
            if code in seen:
                raise _Skip("This employee code is in the file twice.")
            seen.add(code)
            if code in self.existing:
                self._leave(row, code)
                return False
            if code in self.states:
                raise _Skip("This employee code is in another file too.")
            email = row.maybe("email", _email)
            if email and email in self.emails:
                raise _Skip("Another employee has the same email.")
            joining = row.must("joining_date", as_date("joining_date"))
            if joining > self.today:
                raise _Skip("They have not joined yet. Put them in a new hires file.")
            last = row.maybe("last_working_day", as_date("last_working_day"))
            state = (
                row.must("status", v.read_status) if "status" in row.cells else self._state(last)
            )
            if state is m.EmployeeState.ACTIVE:
                last = None
            work: dict[str, Any] = {
                "state": state,
                "grade": row.text("grade", 16),
                "role_title": row.text("role_title", 200),
                "department": row.text("department"),
                "location": row.text("location"),
                "joining_date": joining,
                "probation_end": row.maybe("probation_end", as_date("probation_end")),
                "last_working_day": last,
            }
            person: dict[str, Any] = {"full_name": name, "email": email}
            if state is m.EmployeeState.EXITED:
                # Data minimisation: identity and bank numbers of people who left are not copied.
                private = ("phone", "dob", "pan", "aadhaar", "bank_account", "ifsc", "annual_pay")
                if any(k in row.cells for k in private):
                    row.issue(
                        "note", "They have left, so identity, bank and pay details are not copied."
                    )
            else:
                born = row.maybe("dob", as_date("dob"))
                person |= {
                    "phone": row.text("phone", 32),
                    "dob": born.isoformat() if born else None,
                    "pan": row.maybe("pan", v.read_pan),
                    "aadhaar_last4": row.maybe("aadhaar", v.read_aadhaar_last4),
                    "bank_account": row.maybe("bank_account", v.read_account),
                    "ifsc": row.maybe("ifsc", v.read_ifsc),
                }
                pay = row.maybe("annual_pay", v.read_pay)
                work["ctc_approved"] = {"annual_inr": pay} if pay else None
            self.plan.employees.append(
                EmployeeRow(
                    code, person, work, row.cells.get("manager", ""), None, row.source, row.number
                )
            )
            self._remember(code, state, name, email)
            self._leave(row, code)
            return True

        self.each(table, handle)

    def _state(self, last: date | None) -> m.EmployeeState:
        if last is None:
            return m.EmployeeState.ACTIVE
        return m.EmployeeState.EXITED if last < self.today else m.EmployeeState.NOTICE

    def _find(self, written: str) -> str | None:
        """Who a "reports to" cell means: a code, an email, or a name only one person has."""
        if written in self.states:
            return written
        if code := self.emails.get(written.lower()):
            return code
        # Some systems write "Neha Singh (E102)" or "E102 - Neha Singh".
        for part in written.replace("(", " ").replace(")", " ").split():
            if part in self.states:
                return part
        codes = self.names.get(written.casefold(), set())
        return next(iter(codes)) if len(codes) == 1 else None

    def managers(self) -> None:
        """Link everyone to their manager, once every employee is known."""
        boss_of: dict[str, str] = {}
        for emp in self.plan.employees:
            if not emp.manager:
                continue
            code = self._find(emp.manager)
            loop = code
            while loop is not None and loop != emp.code:
                loop = boss_of.get(loop)
            if code is None:
                why = "Their manager was not found, so this is left empty."
            elif loop == emp.code:
                why = "Their manager reports to them, so this is left empty."
            else:
                emp.manager_code = boss_of[emp.code] = code
                continue
            self.plan.issues.append(
                Issue(emp.source, emp.row, emp.person["full_name"], "note", why)
            )

    def sign_ins(self) -> None:
        """New managers need a sign-in to approve things. Nobody gets any other role."""
        wanted = {e.manager_code for e in self.plan.employees if e.manager_code}
        wanted |= {h.manager_code for h in self.plan.hires}
        for emp in self.plan.employees:
            if emp.code not in wanted or emp.work["state"] is not m.EmployeeState.ACTIVE:
                continue
            email = emp.person["email"]
            if not email:
                why = "They manage people but have no email, so they cannot sign in yet."
            elif email in self.user_emails:
                why = "Someone already signs in with this email, so no new sign-in is made."
            else:
                self.plan.sign_ins.append(emp.code)
                continue
            self.plan.issues.append(
                Issue(emp.source, emp.row, emp.person["full_name"], "note", why)
            )

    # ------------------------------------------------------------ leave

    def _leave(self, row: _Row, code: str) -> bool:
        days = {k: d for k in LEAVE if (d := row.maybe(k, v.read_days)) is not None}
        if not days or code in self.plan.leave or code in self.has_leave:
            return False
        self.plan.leave[code] = days
        return True

    def leave(self, table: Table) -> None:
        seen: set[str] = set()

        def handle(row: _Row) -> bool:
            code = row.need("employee_code", 32)
            if code not in self.states:
                raise _Skip("No employee has this code.")
            if code in seen:
                raise _Skip("This employee code is in the file twice.")
            seen.add(code)
            return self._leave(row, code)

        self.each(table, handle)

    # ------------------------------------------------------------ new hires

    def hires(self, table: Table) -> None:
        as_date = self.dates(table)
        known = {
            e.lower()
            for e in self.session.scalars(
                select(m.Person.email)
                .join(m.Candidate, m.Candidate.person_id == m.Person.id)
                .where(m.Person.email.is_not(None))
            )
            if e
        }
        new = {e.code: e for e in self.plan.employees}

        def handle(row: _Row) -> bool:
            name, email = row.need("full_name"), row.email()
            if email in known:
                return False
            joining = row.must("joining_date", as_date("joining_date"))
            if joining < self.today:
                raise _Skip("The joining date has passed. Put them in an employees file.")
            manager = self._find(row.need("manager"))
            if manager is None:
                raise _Skip("Their manager was not found.")
            imported = new.get(manager)
            can_sign_in = imported is not None and (
                imported.work["state"] is m.EmployeeState.ACTIVE
                and imported.person["email"]
                and imported.person["email"] not in self.user_emails
            )
            if manager not in self.bosses and not can_sign_in:
                raise _Skip("The person they report to is not a manager who can sign in to Relay.")
            self.plan.hires.append(
                HireRow(
                    name=name,
                    email=email,
                    role_title=row.need("role_title"),
                    grade=row.must("grade", v.read_grade),
                    manager_code=manager,
                    joining_date=joining,
                    annual_pay=row.must("annual_pay", v.read_pay),
                )
            )
            known.add(email)
            return True

        self.each(table, handle)

    # ------------------------------------------------------------ applicants

    def _resume(self, row: _Row) -> str:
        if text := row.cells.get("resume_text"):
            return clean(text)
        wanted = row.need("resume_file", 200).replace("\\", "/").rsplit("/", 1)[-1].lower()
        names = [wanted, *(wanted + kind for kind in sorted(RESUME_TYPES))]
        found = next((n for n in names if n in self.upload.resumes), None)
        if found is None:
            raise _Skip("Their resume file is not in the upload.")
        data = self.upload.resumes[found]
        return pdf_text(data) if found.endswith(".pdf") else clean(data.decode("utf-8", "replace"))

    def applicants(self, table: Table) -> None:
        jobs: dict[str, list[m.Job]] = defaultdict(list)
        for job in self.session.scalars(select(m.Job).where(m.Job.open)):
            jobs[job.ref.casefold()].append(job)
            jobs[job.title.casefold()].append(job)
        applied = {
            (job, email)
            for job, email in self.session.execute(
                select(m.Application.job_id, func.lower(m.Person.email)).join(
                    m.Person, m.Person.id == m.Application.person_id
                )
            )
        }

        def handle(row: _Row) -> bool:
            name, email = row.need("full_name"), row.email()
            found = jobs.get(row.need("job").casefold(), [])
            if not found:
                raise _Skip("No open job has this name. Open the job in Hiring first.")
            if len(found) > 1:
                raise _Skip("Several open jobs have this name. Use the job's reference instead.")
            if (found[0].id, email) in applied:
                return False
            if not (self.agreed or v.says_yes(row.cells.get("agreed", ""))):
                raise _Skip("They have not agreed to us reading their resume.")
            if len(self.plan.applicants) >= MAX_APPLICANTS:
                raise _Skip(f"Only {MAX_APPLICANTS} applicants can be added at a time.")
            try:
                resume = self._resume(row)
            except UnreadableResume as exc:
                raise _Skip(str(exc)) from None
            self.plan.applicants.append(ApplicantRow(name, email, found[0].ref, resume))
            applied.add((found[0].id, email))
            return True

        self.each(table, handle)


def _email(cell: str) -> str:
    email = cell.lower()
    if not v.EMAIL.match(email) or len(email) > 320:
        raise v.BadValue("does not look right")
    return email


def make_plan(
    session: Session, tables: list[Table], upload: Upload, *, today: date, agreed: bool = False
) -> Plan:
    """Check every row against the others and against what Relay already has.

    Employees go first whatever order the files came in, because leave, new hires and managers all
    refer to them.
    """
    planner = _Planner(session, upload, today, agreed)
    usable = [t for t in tables if t.kind is not None and not missing(t)]

    def each(kind: str, handle: Callable[[Table], None]) -> None:
        for table in usable:
            if table.kind == kind:
                handle(table)

    each("employees", planner.employees)
    planner.managers()
    each("leave", planner.leave)
    each("new_hires", planner.hires)
    planner.sign_ins()
    each("applicants", planner.applicants)
    return planner.plan


def totals(plan: Plan) -> Counter[str]:
    """How much of each kind would be saved."""
    return Counter(
        employees=len(plan.employees),
        leave_balances=len(plan.leave),
        new_hires=len(plan.hires),
        applicants=len(plan.applicants),
        sign_ins=len(plan.sign_ins),
    )
