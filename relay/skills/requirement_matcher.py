"""`requirement_matcher` (Gauge): which fact shows each requirement is met, and how clearly.

It sees Folio's facts and the requirements, never the resume or who it is about. It gives no
score and turns nobody away: a rule adds up the score, and a person decides. A claim of proof
without a fact to point to counts as no proof. Works with AI off.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from relay.core.engine.ports import SkillOutput
from relay.core.engine.sealed import seal_value
from relay.core.errors import LowConfidence
from relay.models.types import ChatMessage, ModelClient, ModelRequest, ModelUnavailable
from relay.skills.base import SkillManifest, load_manifest, load_prompt

_LEVELS = ("clear", "some", "none")
_CLEAR, _SOME = 0.6, 0.3  # share of a requirement's words found in one fact
_WORD = re.compile(r"[a-z][a-z+#.]*[a-z+#]|[a-z]")
_NUMBERS = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
_YEARS = re.compile(rf"\b(\d{{1,2}}|{'|'.join(_NUMBERS)})\s*\+?\s*(?:years?|yrs?)\b", re.I)
_RANGE = re.compile(r"((?:19|20)\d{2})\s*(?:to|-|\u2013|until)\s*((?:19|20)\d{2})", re.I)
_FILLER = frozenset(
    [
        "a",
        "an",
        "and",
        "any",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "experience",
        "experienced",
        "for",
        "from",
        "good",
        "has",
        "have",
        "in",
        "is",
        "knowledge",
        "least",
        "minimum",
        "must",
        "of",
        "on",
        "or",
        "over",
        "plus",
        "should",
        "some",
        "strong",
        "the",
        "to",
        "tool",
        "tools",
        "use",
        "used",
        "using",
        "with",
        "work",
        "worked",
        "working",
        "works",
        "year",
        "years",
    ]
)


def _stem(word: str) -> str:
    for ending in ("ings", "ing", "ies", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)] + ("y" if ending == "ies" else "")
    return word


def _terms(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text.casefold()) if w not in _FILLER}


def _number(text: str) -> int:
    return int(text) if text.isdigit() else _NUMBERS.index(text.casefold()) + 1


def _years_shown(facts: Sequence[str]) -> int:
    stated = [_number(n) for fact in facts for n in _YEARS.findall(fact)]
    spans = [(int(a), int(b)) for fact in facts for a, b in _RANGE.findall(fact)]
    worked = max(b for _, b in spans) - min(a for a, _ in spans) if spans else 0
    return max([worked, *stated], default=0)


def match_by_words(facts: Sequence[str], requirement: str) -> tuple[str, str | None]:
    """(level, quote) from shared words and years. The result when no model is available."""
    wanted = _terms(requirement)
    if not wanted or not facts:
        return "none", None
    shares = [len(wanted & _terms(fact)) / len(wanted) for fact in facts]
    best = max(range(len(facts)), key=shares.__getitem__)
    if shares[best] < _SOME:
        return "none", None
    asked = _YEARS.search(requirement)
    enough = asked is None or _years_shown(facts) >= _number(asked.group(1))
    return ("clear" if shares[best] >= _CLEAR and enough else "some"), facts[best]


def _from_model(
    rows: Any, facts: Sequence[str], requirements: Sequence[Mapping[str, Any]]
) -> dict[str, tuple[str, str | None]]:
    """The model's answers that point to a real fact and a real requirement."""
    found: dict[str, tuple[str, str | None]] = {}
    for row in rows if isinstance(rows, list) else []:
        try:
            index, level = int(row["requirement"]) - 1, str(row["level"])
            fact = int(row.get("fact") or 0) - 1
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if level not in _LEVELS or not 0 <= index < len(requirements):
            continue
        proven = level != "none" and 0 <= fact < len(facts)
        found[str(requirements[index]["id"])] = (level, facts[fact]) if proven else ("none", None)
    return found


class RequirementMatcherSkill:
    """Implements `SkillPort`."""

    name = "requirement_matcher"

    def __init__(self, router: ModelClient, manifest: SkillManifest | None = None) -> None:
        """Bind the router. The manifest defaults to `definitions/skills/requirement_matcher.yaml`."""
        self.manifest = manifest or load_manifest(self.name)
        self.allowed_actions = list(self.manifest.allowed_actions)
        self._router = router
        self._prompt = load_prompt(self.manifest)

    def run(self, inputs: Mapping[str, Any], *, run_id: Any, step_run_id: Any) -> SkillOutput:
        """Return `{matches}`, sealed: `[{id, level, quote}]`, one per requirement."""
        facts = [str(f) for f in inputs["facts"]]
        requirements = list(inputs["requirements"])
        matches = {str(r["id"]): match_by_words(facts, str(r["text"])) for r in requirements}
        numbered = "\n".join(f"{i}. {fact}" for i, fact in enumerate(facts, 1))
        needs = "\n".join(f"{i}. {r['text']}" for i, r in enumerate(requirements, 1))
        model_id = prompt_version = None
        try:
            result = self._router.complete(
                ModelRequest(
                    skill=self.name,
                    skill_version=str(self.manifest.version),
                    prompt_version=self.manifest.prompt_version,
                    messages=[
                        ChatMessage(role="system", content=self._prompt),
                        ChatMessage(role="user", content=f"Requirements:\n{needs}\n\nFacts:\n{numbered}"),
                    ],
                    output_schema=self.manifest.output_schema,
                    run_id=run_id,
                    step_run_id=step_run_id,
                    max_output_tokens=self.manifest.max_output_tokens,
                )
            )  # fmt: skip
        except (LowConfidence, ModelUnavailable):
            result = None
        if result is not None:
            model_id, prompt_version = result.model_id, result.prompt_version
            if not self._router.is_offline(result.tier):
                matches |= _from_model(result.output.get("matches"), facts, requirements)
        rows = [{"id": k, "level": level, "quote": quote} for k, (level, quote) in matches.items()]
        return SkillOutput(
            output={"matches": seal_value(rows)},
            skill_version=str(self.manifest.version),
            prompt_version=prompt_version,
            model_id=model_id,
        )
