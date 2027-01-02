"""What a joiner has to give before Relay sets anything up, and what is on record afterwards.

The lists live in definitions/tables/onboarding_requirements.yaml. Nothing here returns a value
about a person: only which details are there and which are missing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any

import yaml

from relay.config import REPO_ROOT
from relay.core.errors import PermanentError
from relay.db import models as m

TABLE = REPO_ROOT / "definitions" / "tables" / "onboarding_requirements.yaml"


@cache
def requirements() -> dict[str, Any]:
    """The requirements table."""
    data: dict[str, Any] = yaml.safe_load(TABLE.read_text(encoding="utf-8"))
    return data


def latest_documents(documents: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The newest upload of each kind: a replacement counts instead of the one it replaces."""
    return list({str(d.get("category") or d["id"]): dict(d) for d in documents}.values())


def check_submission(
    documents: Sequence[Mapping[str, Any]], consented_purposes: Sequence[str]
) -> dict[str, Any]:
    """Stop before anything is set up if a document or a consent is missing.

    A missing consent can only be given by the joiner, so HR is never offered a way around it.
    """
    table = requirements()
    given = {str(d["category"]) for d in documents}
    lacking = [label for key, label in table["documents"].items() if key not in given]
    refused = [
        label for key, label in table["consents"].items() if key not in set(consented_purposes)
    ]
    if lacking or refused:
        allowed = ("ask_again", "fail") if refused else ("ask_again", "record_exception", "fail")
        raise PermanentError(
            "The joiner has not given everything needed: " + ", ".join([*lacking, *refused]),
            data={"missing": [*lacking, *refused], "allowed": list(allowed)},
        )
    return {"complete": True, "documents": latest_documents(documents)}


def missing_details(person: m.Person) -> list[str]:
    """Labels of the required details that are not on the person's record."""
    return [
        str(label)
        for name, label in requirements()["details"].items()
        if not getattr(person, name, None)
    ]
