"""What a person may add to a decision, per action (PRD 16.2, issue #69).

A human step's result is what the decider chose plus this output, and later steps read it (the
exit workflow reads an agreed release date). So output is never free-form for a reserved decision
or an approval: each action declares the fields it takes, and anything else is refused. Actions
not listed here take no output.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, model_validator

from relay.core.engine.sealed import seal_value
from relay.db import models as m
from relay.rules.details import check_detail
from relay.rules.joiner import requirements


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResignationAcceptOutput(_Output):
    """The manager may agree an earlier release date, or a buyout of the notice period."""

    release_date: date | None = None
    buyout_agreed: bool = False

    @model_validator(mode="after")
    def _not_both(self) -> ResignationAcceptOutput:
        if self.release_date is not None and self.buyout_agreed:
            raise ValueError("agree a release date or a buyout, not both")
        return self


class InterviewNotesOutput(_Output):
    """What the hiring manager heard, and what they would do. Notes are required."""

    notes: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    recommendation: Literal["yes", "no", "not_sure"]


class ProbationOutput(_Output):
    """The new end date, when the manager extends."""

    extend_until: date | None = None


class CorrectionOutput(_Output):
    """Which detail HR changes and to what, for a request in the person's own words."""

    field: Literal["full_name", "phone", "email", "dob"] | None = None
    new_value: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = (
        None
    )

    @model_validator(mode="after")
    def _both_and_valid(self) -> CorrectionOutput:
        if bool(self.field) != bool(self.new_value):
            raise ValueError("say which detail to change and what to")
        if self.field and self.new_value:
            check_detail(self.field, self.new_value)
        return self


class DetailsOutput(_Output):
    """Details HR read from the documents. Sealed before anything stores them."""

    pan: str | None = None
    bank_account: str | None = None
    ifsc: str | None = None
    aadhaar_last4: str | None = None
    dob: str | None = None

    @model_validator(mode="after")
    def _valid(self) -> DetailsOutput:
        for name, value in self.model_dump(exclude_none=True).items():
            check_detail(name, value)
        return self


class PickOutput(_Output):
    """The alternative a person picked. The engine checks it is one of those offered."""

    value: Annotated[str, StringConstraints(min_length=1, max_length=100)]


class _NoOutput(_Output):
    """This decision takes no extra fields."""


VERIFY_IDENTITY = "employee.verify"

OUTPUTS: dict[str, type[_Output]] = {
    "employment.resignation.accept": ResignationAcceptOutput,
    "hiring.interview.record": InterviewNotesOutput,
    "employment.probation.confirm": ProbationOutput,
    "data_request.correction.decide": CorrectionOutput,
}
# Tasks whose output decides what later steps do. Conflict overrides keep their own rules.
_CHECKED = (m.HumanTaskKind.RESERVED_DECISION, m.HumanTaskKind.APPROVAL)


class OutputRefused(ValueError):
    """The output does not fit this decision."""


def fields_for(action: str) -> type[_Output] | None:
    """The output model an action takes, or None if it takes none."""
    return OUTPUTS.get(action)


def _check(option: str, action: str, output: dict[str, Any]) -> None:
    """Rules that depend on the option chosen."""
    if action == "employment.probation.confirm":
        if option == "extend" and "extend_until" not in output:
            raise OutputRefused("Choose the new end date.")
        if option != "extend" and output:
            raise OutputRefused("Only an extension takes a new end date.")


def _require_missing(task: m.HumanTask, given: Mapping[str, Any]) -> None:
    """Going on without a detail that is missing would only bring the same task back."""
    missing = (task.context_packet or {}).get("missing") or []
    empty = [
        label
        for name, label in requirements()["details"].items()
        if label in missing and name not in given
    ]
    if empty:
        raise OutputRefused(f"Fill in what you read from the documents: {', '.join(empty)}.")


def validate_output(
    task: m.HumanTask, output: Mapping[str, Any] | None, option: str = ""
) -> dict[str, Any]:
    """The output, checked and normalised for this task, or OutputRefused.

    Anything about a person is sealed here, before the decision is stored.
    """
    given = {k: v for k, v in (output or {}).items() if v not in (None, "")}
    if option == "choose_another":
        model: type[_Output] = PickOutput
    elif task.action == VERIFY_IDENTITY and option == "override":
        model = DetailsOutput
    elif task.kind not in _CHECKED:
        return given
    else:
        model = OUTPUTS.get(task.action, _NoOutput)
    checked = _parse(model, given)
    _check(option, task.action, checked)
    if model is DetailsOutput:
        _require_missing(task, checked)
    if model is DetailsOutput:
        return {"details": seal_value(checked)} if checked else {}
    if model is CorrectionOutput and "new_value" in checked:
        checked["new_value"] = seal_value(checked["new_value"])
    return checked


def _parse(model: type[_Output], output: dict[str, Any]) -> dict[str, Any]:
    try:
        parsed = model.model_validate(output)
    except ValidationError as exc:
        problems = "; ".join(e["msg"].removeprefix("Value error, ") for e in exc.errors())
        raise OutputRefused(f"This decision does not take that input: {problems}") from None
    return parsed.model_dump(mode="json", exclude_defaults=True)
