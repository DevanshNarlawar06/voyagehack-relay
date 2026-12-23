"""Hiring without a database: hiding who someone is, refusing unfair needs, adding up a score."""

from __future__ import annotations

import io
from typing import Any

import pytest
from pypdf import PdfWriter

from relay.config import REPO_ROOT
from relay.core.dsl.model import parse_definition
from relay.core.engine.sealed import unseal
from relay.hiring.scoring import not_shown, score, unfair_word
from relay.hiring.text import UnreadableResume, clean, hide_identity, pdf_text
from relay.models.types import ModelUnavailable
from relay.skills.requirement_matcher import RequirementMatcherSkill, match_by_words
from relay.skills.resume_reader import ResumeReaderSkill, lines_as_facts, only_quotes
from relay.workflows import catalogue

RESUME = """Asha Verma
Address: 14 Lake Road, Pune
Phone: +91 90000 12345
asha.verma@mail.test | linkedin.com/in/ashaverma
Date of birth: 12/04/1994
Marital status: Married
Experience
Account manager, Northbay Supplies, 2020 to 2025
Asha managed 42 business accounts
Languages
Hindi and English"""


def test_who_someone_is_is_hidden_and_their_work_is_kept() -> None:
    hidden = hide_identity(RESUME, "Asha Verma")
    for secret in ("Asha", "Verma", "Lake Road", "12345", "asha", "1994", "Married", "linkedin"):
        assert secret.casefold() not in hidden.casefold(), secret
    assert "Account manager, Northbay Supplies, 2020 to 2025" in hidden
    assert "managed 42 business accounts" in hidden and "Hindi and English" in hidden
    assert "[name]" not in hidden.splitlines()  # lines with nothing left are gone


def test_part_of_a_word_is_not_a_name() -> None:
    assert "Dashboards" in hide_identity("Built Dashboards for sales", "Ravi Das")


def _pdf(text: str | None) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    if text:
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page = writer.pages[0]
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        lines = "".join(f"({line}) Tj 0 -14 Td " for line in text.splitlines())
        stream.set_data(f"BT /F1 10 Tf 10 280 Td {lines}ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_pdf_is_read_and_a_scan_or_broken_file_is_refused() -> None:
    assert "managed 42 business accounts" in pdf_text(_pdf(RESUME))
    with pytest.raises(UnreadableResume, match="paste the text"):
        pdf_text(_pdf(None))
    with pytest.raises(UnreadableResume):
        pdf_text(b"%PDF-1.7 not really")
    with pytest.raises(UnreadableResume):
        clean("too short")


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("Young and energetic", "Young"),
        ("Only unmarried women", "unmarried"),
        ("Native English speaker", "Native"),
        ("Builds React Native apps", None),
        ("Has set up single sign-on", None),
        ("Can manage a team of men and machines", "men"),
        ("Manages accounts", None),
    ],
)
def test_needs_about_the_person_are_caught(text: str, word: str | None) -> None:
    assert unfair_word(text) == word


NEEDS: list[dict[str, Any]] = [
    {"id": "r1", "text": "Business accounts", "importance": "high", "must_have": True},
    {"id": "r2", "text": "Hindi", "importance": "medium", "must_have": True},
    {"id": "r3", "text": "CRM", "importance": "low", "must_have": False},
]


def test_the_score_is_simple_arithmetic() -> None:
    assert score(NEEDS, {"r1": "clear", "r2": "clear", "r3": "clear"}) == 100
    assert score(NEEDS, {"r1": "clear", "r2": "some", "r3": "none"}) == 67  # (3 + 1 + 0) / 6
    assert score(NEEDS, {}) == 0 and score([], {}) == 0
    assert not_shown(NEEDS, {"r1": "some", "r3": "none"}) == ["Hindi"]


@pytest.mark.parametrize(
    ("need", "facts", "level"),
    [
        ("3+ years managing business accounts", ["Managed 42 business accounts", "X, 2020 to 2025"], "clear"),
        ("3+ years managing business accounts", ["Managed business accounts", "X, 2024 to 2025"], "some"),
        ("Hotel or travel sales", ["Two hotel chains among main clients"], "some"),
        ("CRM software", ["Ran a store"], "none"),
        ("CRM software", [], "none"),
        # years count the same in words as in digits, and too few are not enough
        ("3+ years building web services", ["Ran web services for six years"], "clear"),
        ("3+ years building web services", ["Ran web services for 6 years"], "clear"),
        ("3+ years building web services", ["Ran web services for two years"], "some"),
    ],
)  # fmt: skip
def test_matching_without_ai(need: str, facts: list[str], level: str) -> None:
    found, quote = match_by_words(facts, need)
    assert found == level
    assert (quote in facts) if level != "none" else quote is None


class Router:
    """A model that answers with `output`, or is down when it is None."""

    def __init__(self, output: dict[str, Any] | None, offline: bool = False) -> None:
        self.output, self.offline, self.seen = output, offline, ""

    def complete(self, request: Any) -> Any:
        self.seen = "\n".join(msg.content for msg in request.messages)
        if self.output is None:
            raise ModelUnavailable("down")
        return type(
            "R", (), {"output": self.output, "tier": "t", "model_id": "m", "prompt_version": "v1"}
        )()

    def is_offline(self, tier: str) -> bool:
        return self.offline


def _read(router: Router) -> list[str]:
    skill = ResumeReaderSkill(router)  # type: ignore[arg-type]
    out = skill.run({"resume": RESUME}, run_id=None, step_run_id=None)
    facts: list[str] = unseal(out.output["facts"])
    return facts


def test_the_reader_drops_anything_that_is_not_in_the_resume() -> None:
    model = Router({"facts": ["Hindi  and english", "Won a Nobel prize"]})
    assert _read(model) == ["Hindi  and english"]
    assert only_quotes(["Won a Nobel prize"], RESUME) == []


@pytest.mark.parametrize("router", [Router(None), Router({"facts": ["junk"]}, offline=True)])
def test_the_reader_works_without_ai(router: Router) -> None:
    assert _read(router) == lines_as_facts(RESUME)
    assert "Experience" not in _read(router)
    assert "Hindi and English" in _read(router)  # only letters, but not a heading


def _match(router: Router) -> list[dict[str, Any]]:
    skill = RequirementMatcherSkill(router)  # type: ignore[arg-type]
    inputs = {"facts": ["Managed 42 business accounts", "Speaks Hindi"], "requirements": NEEDS}
    rows: list[dict[str, Any]] = unseal(
        skill.run(inputs, run_id=None, step_run_id=None).output["matches"]
    )
    return rows


def test_a_claim_without_a_fact_to_point_to_is_not_proof() -> None:
    rows = _match(
        Router(
            {
                "matches": [
                    {"requirement": 1, "level": "clear", "fact": 99},
                    {"requirement": 2, "level": "clear", "fact": 2},
                    {"requirement": 3, "level": "excellent", "fact": 1},
                    {"requirement": 7, "level": "clear", "fact": 1},
                    "nonsense",
                ]
            }
        )
    )
    by_id = {r["id"]: (r["level"], r["quote"]) for r in rows}
    assert by_id == {"r1": ("none", None), "r2": ("clear", "Speaks Hindi"), "r3": ("none", None)}


def test_the_comparer_works_without_ai() -> None:
    assert [r["level"] for r in _match(Router(None))] == ["clear", "clear", "none"]


def test_the_reader_is_never_given_the_requirements_nor_the_comparer_the_resume() -> None:
    path = REPO_ROOT / "definitions" / "workflows" / "hiring.v1.yaml"
    wf = parse_definition(path.read_text(encoding="utf-8"))
    assert catalogue.given(wf.step("read_resume")) == ["resume"]
    assert catalogue.given(wf.step("compare")) == ["facts", "requirements"]
    for writer in ("write_invite", "write_decline"):
        assert not {"result", "resume", "shortlist", "notes", "final"} & set(
            catalogue.given(wf.step(writer))
        )
    assert "result" not in catalogue.given(wf.step("interview_notes"))
    people = {s.id: s.task.assignee_role for s in wf.flat_steps() if s.task}
    assert people == {
        "shortlist": "hr_ops",
        "interview_notes": "manager",
        "final_choice": "manager",
    }
