"""WP7 acceptance (issue #6): every PRD 22 seed scenario reaches its end state; automation >= 85%.

Real onboarding workflow, real rules, skills on the offline mock provider, real HttpConnectors to
the mock service in process, real Postgres. Joiners upload through the real API route with the
signed link the run sent them. Only the clock is fake.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine as SAEngine
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from mocks.app import MockSettings, create_app
from relay.api.document_checks import checklist, person_of_run
from relay.bootstrap import build_engine, in_process_api
from relay.connectors.faults import HttpFaultControl
from relay.connectors.http import load_connectors
from relay.core.audit.verifier import verify_chain
from relay.db import models as m
from relay.rules.retention import RetentionRules
from relay.seeding.generate import read
from relay.seeding.load import load
from relay.seeding.scenarios import ScenarioPlayer, SimulationReport
from tests.simulation.harness import FakeClock, clean

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def report(
    db_url: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[tuple[SimulationReport, sessionmaker, TestClient]]:  # type: ignore[type-arg]
    sa: SAEngine = create_engine(db_url, pool_size=5)
    clean(sa)
    sessions = sessionmaker(bind=sa, expire_on_commit=False)
    with sessions.begin() as s:
        load(s, read())
    app = create_app(MockSettings(slow_seconds=0, timeout_seconds=0))
    transport = httpx.ASGITransport(app=app)
    clock = FakeClock()
    engine = build_engine(sessions, connectors=load_connectors(transport=transport), clock=clock)
    faults = HttpFaultControl("http://mocks", transport=transport)
    api = in_process_api(engine, sessions, tmp_path_factory.mktemp("uploads"))
    result = ScenarioPlayer(engine, sessions, clock, api, faults).play_all(read())
    yield result, sessions, TestClient(app)
    sa.dispose()


def test_every_seed_scenario_reaches_its_end_state(report) -> None:  # type: ignore[no-untyped-def]
    result, _, _ = report
    summary = result.summary()
    assert summary["unexpected"] == [], summary
    assert summary["end_states"] == {"completed": 34, "waiting": 2, "refused": 1}


def test_step_automation_rate_is_at_least_85_percent(report) -> None:  # type: ignore[no-untyped-def]
    result, _, _ = report
    assert result.automation_rate >= 0.85, result.summary()


def test_no_raw_identifier_or_ctc_is_stored_in_plain_text(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, _ = report
    with sessions() as s:
        blobs = [str(r.context) for r in s.scalars(select(m.WorkflowRun))] + [
            str(sr.output) for sr in s.scalars(select(m.StepRun))
        ]
    text = " ".join(blobs)
    ds = read()
    for cand in ds.candidates[:10]:
        assert cand["pan"] not in text and cand["aadhaar"] not in text
        assert str(cand["offer"]["ctc"]) not in text


def test_the_audit_chain_verifies_after_the_whole_seed(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, _ = report
    with sessions() as s:
        assert verify_chain(s).ok


def test_each_joiner_was_sent_a_signed_link_that_ctx_never_holds_in_plain_text(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, mocks = report
    sent = mocks.get("/notify/messages").json()["items"]
    links = [m_["body"] for m_ in sent if "/upload?token=" in m_["body"]]
    assert len(links) == 36  # every approved offer, including the two who never upload
    with sessions() as s:
        contexts = " ".join(str(r.context) for r in s.scalars(select(m.WorkflowRun)))
    for body in links:
        token = body.split("/upload?token=")[1].split()[0]
        assert token not in contexts
        assert body.split("/acknowledge?token=")[1].split()[0] == token
        sign_in = body.split("/join?token=")[1].split()[0]
        assert sign_in not in contexts


def test_a_joiner_becomes_an_employee_once_their_documents_are_checked(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, _ = report
    with sessions() as s:
        runs = s.scalars(select(m.WorkflowRun).where(m.WorkflowRun.definition_name == "onboarding"))
        roles: dict[str, set[str]] = {}
        for run in runs:
            user = s.scalar(select(m.User).where(m.User.person_id == person_of_run(s, run)))
            assert user is not None
            roles.setdefault(run.status.value, set()).add(",".join(user.roles))
        event = m.LifecycleEvent.event_type == "sign_in.employee"
        changed = s.scalars(select(m.LifecycleEvent).where(event))
        assert len(list(changed)) == 34
    assert roles == {"completed": {"employee"}, "waiting": {"new_joiner"}}


def test_the_document_checklist_agrees_with_what_each_run_recorded(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, _ = report
    with sessions() as s:
        runs = s.scalars(select(m.WorkflowRun).where(m.WorkflowRun.definition_name == "onboarding"))
        seen: dict[str, set[str]] = {}
        for run in runs:
            person_id = person_of_run(s, run)
            assert person_id is not None
            statuses = {check.status.value for check in checklist(s, person_id, run)}
            seen.setdefault(run.status.value, set()).update(statuses)
    assert seen == {"completed": {"verified"}, "waiting": {"not_received"}}


def test_every_exception_task_carries_the_analyst_summary(report) -> None:  # type: ignore[no-untyped-def]
    _, sessions, _ = report
    analysed = (
        m.HumanTaskKind.CONFLICT,
        m.HumanTaskKind.LOW_CONFIDENCE,
        m.HumanTaskKind.OUTAGE,
    )
    with sessions() as s:
        tasks = list(s.scalars(select(m.HumanTask).where(m.HumanTask.kind.in_(analysed))))
    assert tasks
    for task in tasks:
        analysis = task.context_packet["analysis"]
        assert analysis["summary"] and analysis["likely_cause"]
        assert analysis["suggested_option"] in (None, *task.options)


def test_every_finished_joiners_aadhaar_expires_30_days_after_it_was_verified(report) -> None:  # type: ignore[no-untyped-def]
    """#107: the date is recorded on the clean path and when HR overrides a mismatch."""
    _, sessions, _ = report
    with sessions() as s:
        docs = list(
            s.scalars(
                select(m.Document)
                .join(m.Employee, m.Employee.person_id == m.Document.person_id)
                .where(
                    m.Document.category == m.DocumentCategory.AADHAAR,
                    m.Employee.state == m.EmployeeState.ACTIVE,
                )
            )
        )
        settled_by_hr = s.scalars(
            select(m.StepRun).where(
                m.StepRun.step_id == "cross_check", m.StepRun.human_touched.is_(True)
            )
        ).all()
    assert len(docs) >= 34 and settled_by_hr
    rule = {"aadhaar": {"while": ["pre_hire", "onboarding"], "after_verification_days": 30}}
    retention = RetentionRules(sessions, lambda: rule, Path("unused"))
    verified = {str(d.id): date.fromisoformat(d.validation["verified_at"][:10]) for d in docs}
    last_kept_day = {doc: day + timedelta(days=30) for doc, day in verified.items()}
    first, last = min(last_kept_day.values()), max(last_kept_day.values())
    assert not set(verified) & set(retention.find_expired(first.isoformat())["documents"])
    after = (last + timedelta(days=1)).isoformat()
    assert set(verified) <= set(retention.find_expired(after)["documents"])


def test_every_model_answer_is_logged_with_its_model_prompt_and_skill_version(report) -> None:  # type: ignore[no-untyped-def]
    """The run page and the audit page explain an agent's step from these columns (PRD 16.3).

    A step a person settled is left out: the model's answer was too unsure and was thrown away.
    """
    _, sessions, _ = report
    with sessions() as s:
        called = set(
            s.scalars(
                select(m.CostEvent.step_run_id)
                .join(m.StepRun, m.StepRun.id == m.CostEvent.step_run_id)
                .where(
                    m.CostEvent.model_id.is_not(None),
                    m.StepRun.kind == m.StepKind.SKILL,
                    m.StepRun.human_touched.is_(False),
                )
            )
        )
        events = s.scalars(select(m.AuditEvent).where(m.AuditEvent.model_id.is_not(None))).all()
        unsure = s.scalars(
            select(m.AuditEvent).where(
                m.AuditEvent.data["task_kind"].astext == "low_confidence",
                m.AuditEvent.action == "step.waiting_human",
            )
        ).all()
        sent = {
            p.id: p.step_run_id
            for p in s.scalars(
                select(m.ModelPayload).where(m.ModelPayload.direction == m.PayloadDirection.OUT)
            )
        }
    assert called and called <= {event.step_run_id for event in events}
    for event in events:
        assert event.prompt_version and event.skill_version
        assert not {"model_id", "prompt_version", "skill_version"} & set(event.data)
    # Each links the masked text that was sent, also when the answer was too unsure to use.
    assert any(event.masked_payload_ref for event in unsure)
    for event in [*events, *(e for e in unsure if e.step_run_id in sent.values())]:
        assert event.masked_payload_ref and sent[event.masked_payload_ref] == event.step_run_id
