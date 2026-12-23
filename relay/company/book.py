"""Everything about the demo company in one place, put together from the files that define it.

Nothing here is written by hand twice: people come from `seed/`, policy numbers from the active
policy packs, and systems from the connector definitions. If HR changes the notice period, the
policy text changes with it. No workflow reads this module.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from relay.config import REPO_ROOT
from relay.core.policy.packs import PolicySet

COMPANY_DIR = REPO_ROOT / "definitions" / "company"
CONNECTORS_DIR = REPO_ROOT / "definitions" / "connectors"
SEED_DIR = REPO_ROOT / "seed"
_FIELD = re.compile(r"\{\{\s*([\w.]+)\s*(?:\|\s*(\w+)\s*)?\}\}")
_FRONT = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)
_NUMBER = re.compile(r"\d+")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Office(_Model):
    """One office."""

    city: str
    note: str


class WorkingWeek(_Model):
    """When people work."""

    days: str
    hours: str
    timezone: str


class Profile(_Model):
    """Who the company is."""

    legal_name: str
    short_name: str
    tagline: str
    about: str
    founded: int
    fictional: bool
    website: str
    offices: list[Office]
    working_week: WorkingWeek
    values: list[str]
    grades: dict[str, str]


class PersonRole(_Model):
    """Someone who signs in, and what they do in Relay."""

    name: str
    roles: list[str]
    decides: list[str]


class EmployeeRow(_Model):
    """An employee, without contact details or identifiers."""

    employee_code: str
    name: str
    job_title: str
    department: str
    grade: str
    location: str
    joined: date
    reports_to: str | None


class Team(_Model):
    """A department in the org chart."""

    department: str
    head: str
    head_title: str
    location: str
    members: list[str]


class CandidateRow(_Model):
    """Someone with an accepted offer. No pay and no identifiers."""

    candidate_ref: str
    name: str
    job_title: str
    department: str
    grade: str
    joining_date: date
    offer_approved: bool


class LeaveRow(_Model):
    """Opening leave balance."""

    employee_code: str
    earned: float
    casual: float
    sick: float


class ExitRow(_Model):
    """Someone who has resigned."""

    employee_code: str
    name: str
    resigned_on: date
    asked_to_leave_on: date


class Policy(_Model):
    """A policy, with today's numbers filled in."""

    id: str
    title: str
    owner: str
    used_by: list[str]
    text: str


class SystemRow(_Model):
    """A practice system Relay talks to."""

    name: str
    operations: list[str]


class Company(_Model):
    """The whole company."""

    profile: Profile
    headcount: int
    departments: dict[str, int]
    roles: list[PersonRole]
    org_chart: list[Team]
    employees: list[EmployeeRow]
    candidates: list[CandidateRow]
    leave_balances: list[LeaveRow]
    exits: list[ExitRow]
    policies: list[Policy]
    systems: list[SystemRow]


def rupees(amount: int) -> str:
    """`2000000` -> `₹20,00,000` (Indian digit grouping)."""
    digits = str(amount)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail])


def policy_values(policies: PolicySet) -> dict[str, Any]:
    """The numbers policy text may use, from the active packs."""
    limits = {}
    for rule in policies.approvals.rules:
        if found := _NUMBER.search(rule.when or ""):
            limits[rule.id] = int(found.group())
    return {
        "labour_rules": policies.labour_rules.tables,
        "retention": policies.retention.categories,
        "approvals": limits,
    }


def fill(text: str, values: Mapping[str, Any]) -> str:
    """Replace each `{{ path }}` with its number. An unknown path is an error, never a blank."""

    def one(match: re.Match[str]) -> str:
        value: Any = values
        for part in match.group(1).split("."):
            if not isinstance(value, Mapping) or part not in value:
                raise KeyError(f"policy text uses {match.group(1)}, which no policy pack has")
            value = value[part]
        return rupees(int(value)) if match.group(2) == "inr" else str(value)

    return _FIELD.sub(one, text)


def load_policies(policies: PolicySet, directory: Path = COMPANY_DIR / "policies") -> list[Policy]:
    """Every company policy, in title order."""
    values = policy_values(policies)
    found = []
    for path in directory.glob("*.md"):
        match = _FRONT.match(path.read_text(encoding="utf-8"))
        if match is None:
            raise ValueError(f"{path.name} has no header")
        text = fill(match.group(2).strip(), values)
        found.append(Policy.model_validate({**yaml.safe_load(match.group(1)), "text": text}))
    return sorted(found, key=lambda p: p.title)


def _fixture(name: str) -> list[dict[str, Any]]:
    path = SEED_DIR / "fixtures" / f"{name}.json"
    rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return rows


def _roles(policies: PolicySet) -> list[PersonRole]:
    users = yaml.safe_load((SEED_DIR / "demo_users.yaml").read_text(encoding="utf-8"))["users"]
    actions = policies.rbac.actions
    decides: dict[str, list[str]] = {}
    for action, spec in actions.items():
        if role := policies.reserved_approver(action):
            decides.setdefault(role, []).append(spec.description.removesuffix(" (reserved)"))
    return [
        PersonRole(
            name=u["display_name"],
            roles=u["roles"],
            decides=[
                d.replace(" (baseline reserved)", "")
                for r in u["roles"]
                for d in decides.get(r, [])
            ],
        )
        for u in users
    ]


@lru_cache(maxsize=1)
def load_profile() -> Profile:
    """The company's own details."""
    text = (COMPANY_DIR / "profile.yaml").read_text(encoding="utf-8")
    return Profile.model_validate(yaml.safe_load(text))


def _systems() -> list[SystemRow]:
    specs = [
        yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(CONNECTORS_DIR.glob("*.yaml"))
    ]
    return [SystemRow(name=s["connector"], operations=list(s["ops"])) for s in specs]


def build(policies: PolicySet) -> Company:
    """The company as it stands today, using the active policies."""
    staff = _fixture("employees")
    by_code = {e["employee_code"]: e for e in staff}
    departments: dict[str, int] = {}
    for e in staff:
        departments[e["department"]] = departments.get(e["department"], 0) + 1
    return Company(
        profile=load_profile(),
        headcount=len(staff),
        departments=departments,
        roles=_roles(policies),
        org_chart=[
            Team(
                department=head["department"],
                head=head["full_name"],
                head_title=head["role_title"],
                location=head["location"],
                members=[
                    f"{e['full_name']}, {e['role_title']}"
                    for e in staff
                    if e["manager_code"] == head["employee_code"]
                ],
            )
            for head in staff
            if head["manager_code"] is None
        ],
        employees=[
            EmployeeRow(
                employee_code=e["employee_code"],
                name=e["full_name"],
                job_title=e["role_title"],
                department=e["department"],
                grade=e["grade"],
                location=e["location"],
                joined=e["joining_date"],
                reports_to=by_code[e["manager_code"]]["full_name"] if e["manager_code"] else None,
            )
            for e in staff
        ],
        candidates=[
            CandidateRow(
                candidate_ref=c["candidate_ref"],
                name=c["full_name"],
                job_title=c["offer"]["role_title"],
                department=c["offer"]["department"],
                grade=c["offer"]["grade"],
                joining_date=c["offer"]["joining_date"],
                offer_approved=c["offer"]["approved"],
            )
            for c in _fixture("candidates")
        ],
        leave_balances=[LeaveRow.model_validate(row) for row in _fixture("leave_balances")],
        exits=[
            ExitRow(
                employee_code=x["employee_code"],
                name=by_code[x["employee_code"]]["full_name"],
                resigned_on=x["resignation_date"],
                asked_to_leave_on=x["requested_last_day"],
            )
            for x in _fixture("exits")
        ],
        policies=load_policies(policies),
        systems=_systems(),
    )
