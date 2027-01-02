"""Importing another system's files end to end: check, import, and what each person can do next."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from mocks.app import MockSettings, create_app
from relay.bootstrap import build_engine, in_process_api
from relay.connectors.http import load_connectors
from relay.core.audit.verifier import verify_chain
from relay.db import models as m
from relay.seeding.generate import read
from relay.seeding.load import load
from tests.simulation.harness import FakeClock, clean
from tests.simulation.test_talent import ADMIN, BOSS, HR, RESUME, World

OWNER = "owner@relay.test"

pytestmark = pytest.mark.db

STAFF = """Employee Number,Employee Name,Work Email,Date of Joining,Designation,Department,Reporting Manager,Employment Status,Last Working Day,PAN Number,Aadhaar Number,Account Number
N1,Maya Sen,maya@newco.test,13/04/2020,Head of Ops,Operations,,Active,,ABCPS1234K,234567890123,12345678901
N2,Omar Ali,omar@newco.test,02/05/2023,Ops Executive,Operations,Maya Sen (N1),Active,,BAD,,1.23E+11
N3,Lata Roy,lata@newco.test,02/05/2021,Ops Executive,Operations,N1,Exited,30/09/2025,ABCPR1234K,234567890123,12345678901
N4,No Date,nodate@newco.test,,Ops Executive,Operations,N1,Active,,,,
N2,Twice Over,twice@newco.test,02/05/2023,Ops Executive,Operations,N1,Active,,,,
"""
LEAVE = "Emp Code,Employee Name,EL,CL,SL\nN1,Maya Sen,12.5,4,6\nN9,Nobody,1,1,1\n"
Files = list[tuple[str, tuple[str, bytes]]]


@pytest.fixture(scope="module")
def world(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    sa = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        load(s, read())
        s.add(m.User(email=BOSS, display_name="Anita Pillai", roles=["manager"]))
    transport = httpx.ASGITransport(app=create_app(MockSettings(slow_seconds=0, timeout_seconds=0)))
    clock = FakeClock()
    engine = build_engine(sessions, connectors=load_connectors(transport=transport), clock=clock)
    api = in_process_api(engine, sessions, Path(tmp_path_factory.mktemp("uploads")))
    made = World(engine, sessions, api, clock)
    made.job = made.open_job().json()["ref"]
    yield made
    sa.dispose()


def _hires(world: World) -> str:
    joins = (world.clock().date() + timedelta(days=20)).isoformat()
    return (
        "Candidate Name,Personal Email,Designation,Grade,Reporting Manager,Date of Joining,Offered CTC\n"
        f'Ira Bose,ira@home.test,Ops Lead,3,maya@newco.test,{joins},"18,00,000"\n'
        f"Jay Das,jay@home.test,Ops Lead,3,Omar Ali,{joins},18 LPA\n"
    )


def _archive(world: World) -> Files:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("leave.csv", LEAVE)  # first on purpose: the order must not matter
        archive.writestr("staff.csv", STAFF)
        archive.writestr("new hires.csv", _hires(world))
        archive.writestr(
            "applicants.csv",
            "Applicant Name,Email,Applied For,Resume,Consent\n"
            "Zara Khan,zara@home.test,Key Account Manager,zara.txt,Yes\n"
            "Yash Jain,yash@home.test,Key Account Manager,zara.txt,\n"
            "Xavier Roy,xavier@home.test,Astronaut,zara.txt,Yes\n",
        )
        archive.writestr("resumes/zara.txt", f"Zara Khan\n{RESUME}")
    return [("files", ("export.zip", out.getvalue()))]


def _check(world: World, files: Files, email: str = OWNER, **data: Any) -> httpx.Response:
    return world.login(email).post("/api/v1/imports/check", files=files, data=data)


def _run(world: World, files: Files, mark: str, **data: Any) -> httpx.Response:
    return world.login(OWNER).post(
        "/api/v1/imports", files=files, data={"fingerprint": mark} | data
    )


def _count(world: World, model: type[m.Base]) -> int:
    with world.sessions() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


def test_only_the_owner_may_import(world: World) -> None:
    for email in (ADMIN, HR, BOSS):
        assert _check(world, _archive(world), email).status_code == 403


def test_checking_explains_everything_and_saves_nothing(world: World) -> None:
    before = [_count(world, t) for t in (m.Person, m.Employee, m.User, m.Application)]
    response = _check(world, _archive(world))
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["totals"] == {
        "employees": 3, "leave_balances": 1, "new_hires": 1, "applicants": 1, "sign_ins": 1,
    }  # fmt: skip
    assert {t["source"]: t["kind"] for t in found["tables"]} == {
        "leave.csv": "leave", "staff.csv": "employees",
        "new hires.csv": "new_hires", "applicants.csv": "applicants",
    }  # fmt: skip
    skipped = {i["who"]: i["message"] for i in found["issues"] if i["level"] == "skipped"}
    assert set(skipped) == {
        "No Date", "Twice Over", "N9", "Jay Das", "Yash Jain", "Xavier Roy",
    }  # fmt: skip
    notes = [i["message"] for i in found["issues"] if i["level"] == "note"]
    assert any("PAN does not look like a PAN" in n for n in notes)
    assert any("They have left" in n for n in notes)
    # Nothing sensitive comes back, not even the value that was wrong.
    assert not any(secret in response.text for secret in ("ABCPS1234K", "2345678", "1.23E"))
    assert [_count(world, t) for t in (m.Person, m.Employee, m.User, m.Application)] == before


def test_importing_needs_the_same_files_and_choices(world: World) -> None:
    files = _archive(world)
    mark = _check(world, files).json()["fingerprint"]
    assert _run(world, files, mark, agreed="true").status_code == 409
    assert _run(world, [("files", ("staff.csv", STAFF.encode()))], mark).status_code == 409


def test_an_import_brings_everyone_in_and_skips_no_decision(world: World) -> None:
    files = _archive(world)
    mark = _check(world, files).json()["fingerprint"]
    response = _run(world, files, mark)
    assert response.status_code == 201, response.text
    assert response.json()["not_started"] == []
    with world.sessions() as s:
        people = {
            e.employee_code: (e, p)
            for e, p in s.execute(
                select(m.Employee, m.Person).join(m.Person, m.Person.id == m.Employee.person_id)
            )
        }
        maya, omar, lata = (people[c] for c in ("N1", "N2", "N3"))
        assert omar[0].manager_id == lata[0].manager_id == maya[0].id
        assert maya[1].aadhaar_last4 == "0123" and maya[1].pan == "ABCPS1234K"
        assert omar[1].pan is None and omar[1].bank_account is None
        assert lata[0].state is m.EmployeeState.EXITED and lata[1].pan is None
        boss = s.scalars(select(m.User).where(m.User.email == "maya@newco.test")).one()
        assert boss.roles == ["manager", "employee"]
        days = s.scalars(
            select(m.LeaveEntry.days)
            .where(m.LeaveEntry.employee_id == maya[0].id)
            .order_by(m.LeaveEntry.days)
        )
        assert [float(d) for d in days] == [4, 6, 12.5]
        event = s.scalars(select(m.AuditEvent).where(m.AuditEvent.action == "data.import")).all()[
            -1
        ]
        assert "Maya" not in json.dumps(event.data) and event.data["totals"]["employees"] == 3
        assert verify_chain(s).ok

    # The new hire waits for the named approver, and onboarding cannot start before that.
    hire = next(
        h for h in world.login(HR).get("/api/v1/hires").json() if h["full_name"] == "Ira Bose"
    )
    assert hire["offer_status"] == "awaiting_approval"
    start = f"/api/v1/hires/{hire['candidate_ref']}/onboarding"
    assert world.login(HR).post(start).status_code == 409

    # The applicant is scored by the normal hiring workflow and waits for HR.
    world.engine.run_until_idle()
    zara = world.login(HR).get("/api/v1/applications", params={"q": "zara"}).json()[0]
    assert (zara["stage"], zara["score"]) == ("shortlist", 83)


def test_importing_again_adds_nothing(world: World) -> None:
    files = _archive(world)
    found = _check(world, files).json()
    assert not found["ready"] and set(found["totals"].values()) == {0}
    before = [_count(world, t) for t in (m.Person, m.Employee, m.LeaveEntry, m.HumanTask)]
    assert _run(world, files, found["fingerprint"]).status_code == 201
    assert [_count(world, t) for t in (m.Person, m.Employee, m.LeaveEntry, m.HumanTask)] == before


def test_an_import_never_gives_an_existing_sign_in_more_rights(world: World) -> None:
    rows = (
        "Emp ID,Name,Email,DOJ,Manager\n"
        "Q1,Fake Auditor,auditor@relay.test,2020-01-01,\nQ2,Report One,q2@newco.test,2021-01-01,Q1\n"
        "Q3,Loop A,q3@newco.test,2021-01-01,Q4\nQ4,Loop B,q4@newco.test,2021-01-01,Q3\n"
    )
    files: Files = [("files", ("more.csv", rows.encode()))]
    found = _check(world, files).json()
    assert found["totals"]["sign_ins"] == 1  # only Loop A's or B's manager, never the auditor
    assert any("already signs in" in i["message"] for i in found["issues"])
    assert any("reports to them" in i["message"] for i in found["issues"])
    assert _run(world, files, found["fingerprint"]).status_code == 201
    with world.sessions() as s:
        auditor = s.scalars(select(m.User).where(m.User.email == "auditor@relay.test")).one()
        assert auditor.roles == ["auditor"] and auditor.person_id is None


def test_a_new_system_needs_only_a_column_choice(world: World) -> None:
    rows = b"Emp ID,Name,DOJ,Squad\nW1,Tia Paul,2020-01-01,Blue\n"
    files: Files = [("files", ("odd.csv", rows))]
    choices = json.dumps({"odd.csv": {"columns": {"Squad": "department"}}})
    found = _check(world, files, choices=choices).json()
    assert _run(world, files, found["fingerprint"], choices=choices).status_code == 201
    with world.sessions() as s:
        row = s.scalars(select(m.Employee).where(m.Employee.employee_code == "W1")).one()
        assert row.department == "Blue"
    assert _check(world, files, choices="[").status_code == 422
