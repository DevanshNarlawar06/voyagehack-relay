"""Job requirements: refusing unfair ones, and adding up the score.

AI only points to the line that shows a requirement is met. The score is this arithmetic, so the
same evidence always gives the same number and anyone can check it by hand.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Importance = Literal["high", "medium", "low"]
Level = Literal["clear", "some", "none"]
WEIGHT: dict[str, int] = {"high": 3, "medium": 2, "low": 1}
PROOF: dict[str, float] = {"clear": 1.0, "some": 0.5, "none": 0.0}

# Ordinary work phrases that contain a word on the list below.
_FINE = re.compile(
    r"\b(?:react|cloud|ai|digital)[ -]native\b|\bsingle[ -](?:sign[ -]on|page)\b|\bman[ -]hours?\b",
    re.I,
)
_UNFAIR = re.compile(
    r"\b(young|youthful|old|age|aged|male|female|man|men|woman|women|boys?|girls?|gender|married|"
    r"unmarried|single|bachelor|pregnan\w*|children|religion|hindu|muslim|christian|sikh|jain|"
    r"caste|brahmin|native|good.?looking|attractive|photo|fair skin|complexion|disabilit\w*)\b",
    re.I,
)  # fmt: skip


class Requirement(BaseModel):
    """One thing the job needs."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    importance: Importance = "medium"
    must_have: bool = False


def unfair_word(text: str) -> str | None:
    """The word that makes a requirement about the person and not the work, if there is one."""
    found = _UNFAIR.search(_FINE.sub("", text))
    return found.group(0) if found else None


def score(requirements: Sequence[Mapping[str, Any]], levels: Mapping[str, str]) -> int:
    """0 to 100: proof (clear 1, some half, none 0) times importance, over the most possible."""
    total = sum(WEIGHT[r["importance"]] for r in requirements)
    if not total:
        return 0
    got = sum(WEIGHT[r["importance"]] * PROOF[levels.get(r["id"], "none")] for r in requirements)
    return int(100 * got / total + 0.5)


def not_shown(requirements: Sequence[Mapping[str, Any]], levels: Mapping[str, str]) -> list[str]:
    """Must-haves the resume does not show. It marks them; it never removes anyone."""
    return [
        r["text"] for r in requirements if r["must_have"] and levels.get(r["id"], "none") == "none"
    ]
