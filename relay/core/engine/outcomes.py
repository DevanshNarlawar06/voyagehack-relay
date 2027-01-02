"""Which of a workflow's promised results a run has, from its own record.

The engine uses this to refuse to complete a run with a result missing. The evaluation uses it
next to its own, independent look at the systems (`relay/evaluation`), so the two can disagree.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from relay.core.dsl.model import Outcome, WorkflowDefinition
from relay.core.policy import cel
from relay.db import models as m

OutcomeState = Literal["met", "missing", "not_expected", "exception", "deferred"]


@dataclass(frozen=True, slots=True)
class OutcomeStatus:
    """One promised result. `note` is safe to show: it never holds a value about a person."""

    outcome: Outcome
    state: OutcomeState
    note: str = ""


def _holds(expr: str, activation: dict[str, Any]) -> bool:
    try:
        return cel.evaluate_bool(expr, activation)
    except cel.CelError:
        return False  # a value it needs is not there, so the result is not shown


def assess(
    wf: WorkflowDefinition, rows: Mapping[str, m.StepRun], activation: dict[str, Any]
) -> list[OutcomeStatus]:
    """Every promised result with its state. A failed step or an unsupported claim is `missing`."""
    found = []
    for o in wf.outcomes:
        row = rows.get(o.step)
        output = dict((row.output if row else None) or {})
        if o.when and not _holds(o.when, activation):
            found.append(OutcomeStatus(o, "not_expected", "This run did not need it."))
        elif "exception" in output:
            found.append(OutcomeStatus(o, "exception", "A person recorded an exception."))
        elif "deferred" in output:
            found.append(OutcomeStatus(o, "deferred", "Handed to a follow-up with its own owner."))
        elif row is None or row.status is not m.StepStatus.SUCCEEDED:
            found.append(OutcomeStatus(o, "missing", "The step that does this did not succeed."))
        elif (row.input or {}).get("overridden"):
            found.append(OutcomeStatus(o, "missing", "The step was overridden, not done."))
        elif o.that and not _holds(o.that, {**activation, "result": output}):
            found.append(OutcomeStatus(o, "missing", "The step ran, but this was not confirmed."))
        else:
            found.append(OutcomeStatus(o, "met"))
    return found


def unmet(
    wf: WorkflowDefinition, rows: Mapping[str, m.StepRun], activation: dict[str, Any]
) -> list[OutcomeStatus]:
    """The promised results that are missing."""
    return [status for status in assess(wf, rows, activation) if status.state == "missing"]


def steps_between(wf: WorkflowDefinition, first: str, last: str) -> list[str]:
    """`first`, `last` and every step on a path between them, in the workflow's order."""
    steps = wf.flat_steps()
    after: set[str] = {first}
    for _ in steps:  # enough passes for any order the steps are written in
        after |= {s.id for s in steps if after & set(s.needs)}
    before: set[str] = {last}
    needs = {s.id: s.needs for s in steps}
    todo = [last]
    while todo:
        for need in needs[todo.pop()]:
            if need not in before:
                before.add(need)
                todo.append(need)
    return [s.id for s in steps if s.id in after & before or s.id in (first, last)]
