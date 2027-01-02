"""A whole Relay for one test: real engine, real API, simulated systems, its own database.

Journeys go through the API as a person would, and look at the simulated systems directly to see
what really happened, never at what the run says about itself.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import Engine as SAEngine
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mocks.app import MockSettings, create_app
from relay.api.ratelimit import login_limiter
from relay.bootstrap import build_engine, build_evaluator, in_process_api
from relay.connectors.faults import HttpFaultControl
from relay.connectors.http import load_connectors
from relay.core.audit.verifier import verify_chain
from relay.core.engine.engine import Engine
from relay.core.engine.sealed import unseal
from relay.db import models as m
from relay.seeding.generate import read
from relay.seeding.scenarios import CONSENTED, PDF, sidecars
from tests.simulation.harness import FakeClock

HR, ADMIN = "hr.ops@relay.test", "hr.admin@relay.test"
NEHA_EMAIL = "neha.singh@relay.test"
OFFERS, FINANCE = "offer.approver@relay.test", "finance.approver@relay.test"
JOINS = "2026-12-01"
SYSTEMS = {
    "account": "directory/accounts",
    "laptop": "assets/laptops",
    "card": "access/cards",
    "payroll": "payroll/employees",
    "pf": "statutory/pf",
}
_OPEN = (m.HumanTaskStatus.OPEN, m.HumanTaskStatus.CLAIMED)


class Journey:
    """Drives joiners, leavers and requests, and shows the state they leave behind."""

    def __init__(self, sa_engine: SAEngine, folder: Path) -> None:
        """Start Relay on a seeded database with the simulated systems keeping state on disk."""
        self.sessions = sessionmaker(bind=sa_engine, expire_on_commit=False)
        self.folder = folder
        self.clock = FakeClock()
        self.start_systems()
        self.start_relay()

    # ------------------------------------------------ processes

    def start_systems(self) -> None:
        """Start, or restart, the simulated systems. Their records are in a file."""
        settings = MockSettings(
            slow_seconds=0, timeout_seconds=0, state_file=str(self.folder / "systems.db")
        )
        self.app = create_app(settings)
        self.transport = httpx.ASGITransport(app=self.app)
        self.systems = TestClient(self.app)
        self.faults = HttpFaultControl("http://mocks", transport=self.transport)

    def start_relay(self, worker: str = "w1") -> Engine:
        """Start, or restart, Relay: a new engine and API over the same database."""
        self.engine = build_engine(
            self.sessions,
            connectors=load_connectors(transport=self.transport),
            clock=self.clock,
            worker_id=worker,
        )
        self.api = in_process_api(self.engine, self.sessions, self.folder)
        return self.engine

    def settle(self, rounds: int = 4) -> None:
        """Let Relay work, with ten minutes between rounds so that retries come due."""
        for _ in range(rounds):
            self.engine.run_until_idle()
            self.clock.advance(minutes=10)
        self.engine.run_until_idle()

    def fault(self, system: str, kind: str) -> None:
        """Make a system misbehave."""
        asyncio.run(self.faults.add(system, kind))

    def clear_faults(self) -> None:
        """Make every system behave again."""
        asyncio.run(self.faults.clear())

    # ------------------------------------------------ people

    def login(self, email: str) -> TestClient:
        """An API client signed in as this person."""
        login_limiter.reset()
        token = self.api.post("/api/v1/auth/demo-login", json={"email": email}).json()["token"]
        return TestClient(self.api.app, headers={"Authorization": f"Bearer {token}"})

    def email_for(self, task: m.HumanTask) -> str:
        """Who a task is for."""
        with self.sessions() as s:
            if task.assignee_user_id:
                return str(s.get_one(m.User, task.assignee_user_id).email)
            users = s.scalars(select(m.User).order_by(m.User.email))
            return str(next(u.email for u in users if task.assignee_role in u.roles))

    # ------------------------------------------------ tasks

    def tasks(self, run_id: uuid.UUID | None = None) -> list[m.HumanTask]:
        """Open tasks, oldest first."""
        query = select(m.HumanTask).where(m.HumanTask.status.in_(_OPEN))
        if run_id:
            query = query.where(m.HumanTask.run_id == run_id)
        with self.sessions() as s:
            return list(s.scalars(query.order_by(m.HumanTask.created_at)))

    def task(self, run_id: uuid.UUID | None = None, action: str | None = None) -> m.HumanTask:
        """The one open task of a run, or of an action in it."""
        found = [t for t in self.tasks(run_id) if action in (None, t.action)]
        assert len(found) == 1, [(t.action, t.options) for t in found]
        return found[0]

    def shown(self, task: m.HumanTask) -> dict[str, Any]:
        """The task as the person it is for sees it."""
        rows = self.login(self.email_for(task)).get("/api/v1/tasks").json()
        return next(r for r in rows if r["id"] == str(task.id))  # type: ignore[no-any-return]

    def decide(
        self,
        task: m.HumanTask,
        option: str,
        reason: str = "",
        *,
        by: str | None = None,
        output: Mapping[str, Any] | None = None,
        expect: int = 200,
    ) -> httpx.Response:
        """Decide through the API as the right person, or as `by`."""
        body = {"option": option, "reason": reason} | ({"output": dict(output)} if output else {})
        response = self.login(by or self.email_for(task)).post(
            f"/api/v1/tasks/{task.id}/decide", json=body
        )
        assert response.status_code == expect, response.text
        self.engine.run_until_idle()
        return response

    # ------------------------------------------------ joining

    def offer(self, name: str = "Ira Menon", grade: str = "G2", **change: Any) -> str:
        """An approved offer. Returns the candidate number."""
        hr = self.login(HR)
        body = {
            "full_name": name,
            "personal_email": f"{name.lower().replace(' ', '.')}@relay.test",
            "role_title": "Analyst",
            "grade": grade,
            "manager_code": hr.get("/api/v1/hires/managers").json()[0]["employee_code"],
            "joining_date": JOINS,
            "annual_ctc_inr": 987654,
        }
        response = hr.post("/api/v1/hires", json=body | change)
        assert response.status_code == 201, response.text
        ref = str(response.json()["candidate_ref"])
        task = next(t for t in self.tasks() if (t.context_packet or {}).get("candidate_ref") == ref)
        self.decide(task, "approve", by=OFFERS)
        return ref

    def start_onboarding(self, ref: str) -> uuid.UUID:
        """Press the button on the Hires page."""
        response = self.login(HR).post(f"/api/v1/hires/{ref}/onboarding")
        assert response.status_code == 201, response.text
        self.engine.run_until_idle()
        return uuid.UUID(response.json()["run_id"])

    def onboard(self, name: str = "Ira Menon", grade: str = "G2", **change: Any) -> uuid.UUID:
        """An onboarding that is waiting for the joiner's documents."""
        return self.start_onboarding(self.offer(name, grade, **change))

    def cards(self, name: str = "Ira Menon", **change: Any) -> dict[str, dict[str, Any]]:
        """Readable, matching documents for someone, with any field changed."""
        documents = dict(read().candidates[0]["documents"], full_name=name, joining_date=JOINS)
        initial = name.split()[-1][0].upper()
        documents["pan"] = documents["pan"][:4] + initial + documents["pan"][5:]
        return sidecars({"documents": documents | change})

    def token(self, run_id: uuid.UUID, link: str = "invite") -> str:
        """The joiner's current link for documents (`invite`) or policies (`policy_invite`)."""
        return str(unseal(self.run(run_id).context["ctx"][link]["token"]))

    def upload(
        self,
        run_id: uuid.UUID,
        cards: Mapping[str, Mapping[str, Any]],
        *,
        readable: bool = True,
        consents: Sequence[str] = CONSENTED,
        expect: int = 201,
    ) -> httpx.Response:
        """Send documents on the joiner's page."""
        data: dict[str, Any] = {
            "token": self.token(run_id),
            "categories": list(cards),
            "consents": list(consents),
        }
        if readable:
            data["sidecars"] = json.dumps(cards)
        files = [("files", (f"{c}.pdf", PDF, "application/pdf")) for c in cards]
        response = self.api.post("/api/v1/documents", data=data, files=files)
        assert response.status_code == expect, response.text
        self.settle(2)
        return response

    def accept_policies(self, run_id: uuid.UUID) -> None:
        """Accept the policies on the joiner's page."""
        token = self.token(run_id, "policy_invite")
        response = self.api.post("/api/v1/policies/acknowledgements", json={"token": token})
        assert response.status_code in (200, 201), response.text
        self.engine.run_until_idle()

    def joined(self, name: str = "Ira Menon", grade: str = "G2") -> uuid.UUID:
        """A finished onboarding."""
        run_id = self.onboard(name, grade)
        self.upload(run_id, self.cards(name))
        self.accept_policies(run_id)
        assert self.run(run_id).status is m.RunStatus.COMPLETED
        return run_id

    # ------------------------------------------------ leaving

    def resign(self, code: str, last_day: str = "2026-12-20", **change: Any) -> dict[str, Any]:
        """Record a resignation. Returns the API's answer."""
        payload = {
            "employee_code": code,
            "resignation_date": self.clock.now.date().isoformat(),
            "requested_last_day": last_day,
            "reason": "Moving city",
            "buyout_requested": False,
            "subject_label": code,
        }
        extra = {k: change.pop(k) for k in ("event_id",) if k in change}
        response = self.login(HR).post(
            "/api/v1/events",
            json={
                "event": "employment.resignation.submitted",
                "payload": payload | change,
                "subject_id": code,
                **extra,
            },
        )
        assert response.status_code in (200, 201, 202), response.text
        self.engine.run_until_idle()
        return dict(response.json())

    def leaving(self, code: str) -> uuid.UUID:
        """An accepted exit, on the evening of the last working day."""
        run_id = uuid.UUID(self.resign(code)["run_ids"][0])
        self.decide(self.task(run_id), "accept")
        self.clock.advance(days=200)
        self.settle()
        return run_id

    # ------------------------------------------------ state

    def run(self, run_id: uuid.UUID) -> m.WorkflowRun:
        """A run as it is now."""
        with self.sessions() as s:
            return s.get_one(m.WorkflowRun, run_id)

    def runs(self, name: str) -> list[m.WorkflowRun]:
        """Every run of a workflow, oldest first."""
        with self.sessions() as s:
            query = select(m.WorkflowRun).where(m.WorkflowRun.definition_name == name)
            return list(s.scalars(query.order_by(m.WorkflowRun.started_at)))

    def step(self, run_id: uuid.UUID, step_id: str) -> m.StepRun:
        """One step of a run."""
        with self.sessions() as s:
            return s.scalars(
                select(m.StepRun).where(m.StepRun.run_id == run_id, m.StepRun.step_id == step_id)
            ).one()

    def employee(self, run_id: uuid.UUID) -> m.Employee:
        """The employee an onboarding is about."""
        with self.sessions() as s:
            return s.get_one(m.Employee, self.run(run_id).employee_id)

    def person(self, run_id: uuid.UUID) -> m.Person:
        """The person an onboarding is about."""
        with self.sessions() as s:
            return s.get_one(m.Person, self.employee(run_id).person_id)

    def records(self, system: str, code: str) -> list[dict[str, Any]]:
        """What a simulated system holds for someone."""
        url = f"/{SYSTEMS[system]}"
        return list(self.systems.get(url, params={"employee_code": code}).json()["items"])

    def external(self, code: str) -> dict[str, list[str]]:
        """The status of every record of someone, per system."""
        return {k: [r["status"] for r in self.records(k, code)] for k in SYSTEMS}

    def tamper(self, system: str, code: str, **changes: Any) -> None:
        """Change someone's record in a system behind Relay's back, or delete it with no changes."""
        name = SYSTEMS[system].split("/")[0]
        for record in self.records(system, code):
            url = f"/_control/systems/{name}/{record['id']}"
            done = self.systems.patch(url, json=changes) if changes else self.systems.delete(url)
            assert done.status_code in (200, 204), done.text

    def ordered_by_hand(self, code: str) -> None:
        """Someone in IT orders a second laptop, outside Relay."""
        (first,) = self.records("laptop", code)
        made = self.systems.post(
            "/assets/laptops",
            json={"employee_code": code, "sku": first["sku"], "client_reference": "by-hand"},
            headers={"Idempotency-Key": "by-hand"},
        )
        assert made.status_code in (200, 201), made.text
        assert len(self.records("laptop", code)) == 2

    def messages(self, recipient: str = "") -> list[str]:
        """Messages that were sent, oldest first."""
        items = self.systems.get("/notify/messages").json()["items"]
        return [str(i["body"]) for i in items if recipient in i["recipient"]]

    def audit(self, action: str) -> list[m.AuditEvent]:
        """Audit events of one action."""
        with self.sessions() as s:
            return list(s.scalars(select(m.AuditEvent).where(m.AuditEvent.action == action)))

    def evaluate(self, run_id: uuid.UUID) -> m.RunEvaluation:
        """Evaluate every finished run, and return this one's result."""
        build_evaluator(self.engine).evaluate_all()
        with self.sessions() as s:
            return s.scalars(select(m.RunEvaluation).where(m.RunEvaluation.run_id == run_id)).one()

    def intact(self) -> bool:
        """Whether the audit chain still verifies."""
        with self.sessions() as s:
            return verify_chain(s).ok

    def session(self) -> Session:
        """A session for a test that looks at, or breaks, the database itself."""
        return self.sessions()
