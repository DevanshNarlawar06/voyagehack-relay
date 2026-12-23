"""The demo company: complete, fictional, and told from the same files the workflows use."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from relay.api.app import create_app
from relay.api.deps import ApiServices, get_session
from relay.company.book import build, fill, load_profile, rupees
from relay.config import REPO_ROOT, get_config
from relay.core.policy import PolicyService
from relay.core.policy.packs import load_dir
from relay.core.policy.service import DEFAULT_POLICY_DIR
from relay.workflows.catalogue import load_workflows

POLICIES, _ = load_dir(DEFAULT_POLICY_DIR)
COMPANY = build(POLICIES)


def test_it_covers_what_the_starter_kit_lists() -> None:
    assert COMPANY.profile.fictional and COMPANY.headcount == len(COMPANY.employees) == 46
    assert COMPANY.candidates and COMPANY.leave_balances and COMPANY.exits
    assert sum(len(t.members) + 1 for t in COMPANY.org_chart) == COMPANY.headcount
    assert {p.id for p in COMPANY.policies} >= {
        "onboarding", "leave", "notice-period", "exit-and-settlement", "hiring",
    }  # fmt: skip
    assert {s.name for s in COMPANY.systems} >= {
        "ticketing", "assets", "access", "directory", "payroll",
    }  # fmt: skip


def test_it_shows_no_contact_details_pay_or_identifiers() -> None:
    text = COMPANY.model_dump_json()
    for name in ("employees", "candidates"):
        rows = json.loads((REPO_ROOT / "seed" / "fixtures" / f"{name}.json").read_text("utf-8"))
        for row in rows:
            for field in ("email", "phone", "dob", "pan", "aadhaar", "bank_account", "ifsc"):
                assert row[field] not in text, field
            if "offer" in row:
                assert str(row["offer"]["ctc"]) not in text


def test_everyone_with_a_role_says_what_they_decide() -> None:
    decides = {r.name: r.decides for r in COMPANY.roles}
    assert any("final settlement" in d for d in decides["Dev Malhotra"])
    assert any("Choose who to hire" in d for d in decides["Anita Pillai"])
    assert any("Shortlist" in d for d in decides["Rohan Das"])
    assert not decides["Leela Iyer"]


def test_policy_text_has_the_numbers_the_workflows_use() -> None:
    text = {p.id: p.text for p in COMPANY.policies}
    assert "60 days for G3" in text["notice-period"]
    assert "15 days for everyone" in text["notice-period"]
    assert "₹20,00,000" in text["exit-and-settlement"]
    assert "₹1,50,000" in text["it-equipment"]
    assert "{{" not in "".join(text.values())


def test_grouped_grades_in_the_text_really_share_a_rule() -> None:
    notice = POLICIES.labour_rules.tables["notice_days"]["by_grade"]
    assert notice["G1"] == notice["G2"] and notice["G4"] == notice["G5"]
    probation = POLICIES.labour_rules.tables["probation_months_by_grade"]["rows"]
    assert probation["G1"] == probation["G2"] == probation["G3"]
    assert probation["G4"] == probation["G5"]


def test_policies_name_real_workflows() -> None:
    known = {*load_workflows(), "helpdesk", "hiring"}
    assert all(set(p.used_by) <= known for p in COMPANY.policies)


def test_an_unknown_number_is_an_error() -> None:
    with pytest.raises(KeyError, match=r"no\.such"):
        fill("{{ no.such }}", {})


@pytest.mark.parametrize(
    ("amount", "shown"), [(900, "₹900"), (150000, "₹1,50,000"), (2000000, "₹20,00,000")]
)
def test_rupees(amount: int, shown: str) -> None:
    assert rupees(amount) == shown


@pytest.fixture
def client(db_session: Session) -> Iterator[Any]:
    def make(demo: bool) -> TestClient:
        config = get_config()
        app_config = config.app.model_copy(update={"demo_mode": demo})
        config = config.model_copy(update={"app": app_config})
        app = create_app(ApiServices(policy=PolicyService(), config=config))
        app.dependency_overrides[get_session] = lambda: db_session
        return TestClient(app)

    yield make


@pytest.mark.db
def test_it_opens_without_signing_in_and_only_in_demo_mode(client: Any) -> None:
    api = client(True)
    assert api.get("/api/v1/company").json()["profile"]["legal_name"] == load_profile().legal_name
    assert api.get("/api/v1/company/profile").json()["short_name"] == "TBO"
    assert len(api.get("/api/v1/company/policies").json()) == len(COMPANY.policies)
    assert api.get("/api/v1/company/policies/leave").json()["title"] == "Leave"
    assert api.get("/api/v1/company/policies/nope").status_code == 404
    assert api.post("/api/v1/company").status_code == 405
    assert client(False).get("/api/v1/company").status_code == 404
