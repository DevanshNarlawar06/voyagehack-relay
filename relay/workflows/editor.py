"""HR's edits to a workflow: a small set of structured changes, never YAML (PRD 11.1).

HR can change reminder times, take out optional steps and add ready-made ones. `apply_changes`
builds the next version from the live one and refuses anything else. The steps where a person
decides are compared with the live version at the end, so no edit can remove or weaken one, even
if a rule above missed it.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from relay.core.dsl.model import (
    HumanTaskSpec,
    Sla,
    Step,
    WorkflowDefinition,
    parse_definition,
    parse_duration,
)
from relay.workflows.catalogue import WorkflowInfo, expressions, reads, step_info

ADDED_PREFIX = "hr_"
CHECK = "hr.check"
FIRST_CUSTOM_VERSION = 1001  # shipped versions count from 1, so the two can never collide
_OPTIONAL_AREAS = ("comms.", "calendar.")
_CHECKERS = {"hr_ops": "HR", "manager": "A manager"}

Hours = Annotated[int, Field(ge=1, le=2160)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StepSettings(_Model):
    """New reminder times for one step. A field left out stays as it is."""

    remind_after_hours: list[Hours] | None = Field(default=None, max_length=4)
    escalate_after_hours: Hours | None = None


class AddedStep(_Model):
    """A ready-made step, placed after another one."""

    id: str = Field(pattern=r"^hr_[a-z0-9_]{1,40}$")
    block: Literal["wait", "check", "message"]
    after: str
    days: int | None = Field(default=None, ge=1, le=90)
    who: Literal["hr_ops", "manager"] | None = None
    text: str | None = Field(default=None, max_length=500)


class Changes(_Model):
    """Everything HR changed, relative to the live version."""

    settings: dict[str, StepSettings] = Field(default_factory=dict)
    removed: list[str] = Field(default_factory=list)
    added: list[AddedStep] = Field(default_factory=list, max_length=20)


class ChangeRefused(ValueError):
    """The changes cannot go live. `problems` are sentences HR can act on."""

    def __init__(self, problems: list[str]) -> None:
        """Keep every problem, not only the first."""
        self.problems = problems
        super().__init__(" ".join(problems))


def can_remind(step: Step) -> bool:
    """True for steps that wait on somebody, where reminder times mean something."""
    return step.sla is not None or step.kind == "human" or step.for_subject_action is not None


def lock_reason(step: Step, info: WorkflowInfo) -> str | None:
    """Why HR cannot take this step out, or None if they can."""
    if step.id.startswith(ADDED_PREFIX):
        return None
    if step.kind == "human":
        return "A person has to decide here."
    words = info.steps.get(step.id)
    if words and words.keep:
        return words.keep
    if not step.action.startswith(_OPTIONAL_AREAS):
        return "Later steps depend on this one."
    return None


def missing_facts(wf: WorkflowDefinition) -> list[tuple[Step, str]]:
    """(step, fact) pairs where a step reads something no earlier step provides."""
    steps = {s.id: s for s in wf.flat_steps()}
    before: dict[str, set[str]] = {}

    def provided(step_id: str) -> set[str]:
        if step_id not in before:
            found: set[str] = set(wf.context)
            for need in steps[step_id].needs:
                found |= provided(need) | set(steps[need].outputs)
            before[step_id] = found
        return before[step_id]

    problems = [
        (step, fact)
        for step in steps.values()
        for fact in reads(expressions(step))
        if fact not in provided(step.id)
    ]
    return problems


def _hours(durations: list[str]) -> list[int]:
    return [int(parse_duration(d).total_seconds() // 3600) for d in durations]


def reminders(step: Step) -> tuple[list[int], int | None]:
    """(remind after these hours, tell someone after this many hours)."""
    if step.sla is None:
        return [], None
    delay = step.sla.escalate_delay
    return _hours(step.sla.remind_at), int(delay.total_seconds() // 3600) if delay else None


def _with_settings(step: Step, new: StepSettings) -> Step:
    old = step.sla or Sla()
    update: dict[str, object] = {}
    if new.remind_after_hours is not None:
        update["remind_at"] = [f"{h}h" for h in sorted(set(new.remind_after_hours))]
    if new.escalate_after_hours is not None:
        update["escalate_after"] = f"{new.escalate_after_hours}h"
        update["escalate_to"] = old.escalate_to or "hr_ops"
    return step.model_copy(update={"sla": old.model_copy(update=update)})


def _literal(text: str) -> str:
    """A CEL string literal holding exactly `text`."""
    return json.dumps(text, ensure_ascii=False)


def _new_step(added: AddedStep, info: WorkflowInfo, needs: list[str], when: str | None) -> Step:
    text = (added.text or "").strip()
    if added.block == "wait":
        if added.days is None:
            raise ChangeRefused(["Say how many days to wait."])
        until = f"timestamp(now) + duration('{added.days * 24}h')"
        return Step(id=added.id, needs=needs, when=when, kind="wait", action="hr.wait", until=until)
    if not text:
        raise ChangeRefused(["Write what the added step should say."])
    if added.block == "check":
        if added.who is None:
            raise ChangeRefused(["Choose who does the check."])
        spec = HumanTaskSpec(
            assignee_role=added.who, options=["done"], context_from=[_literal(text)]
        )
        return Step(id=added.id, needs=needs, when=when, kind="human", action=CHECK, task=spec)
    if info.message_to is None:
        raise ChangeRefused(["This workflow has nobody to send a message to."])
    return Step(
        id=added.id,
        needs=needs,
        when=when,
        kind="connector",
        uses="notify.email",
        action="comms.send",
        inputs={"recipient": info.message_to.to, "body": _literal(text)},
    )


def _insert(steps: list[Step], added: AddedStep, info: WorkflowInfo) -> list[Step]:
    """Put a step after another: whatever followed that one now follows the new one."""
    before = next((s for s in steps if s.id == added.after), None)
    if before is None:
        raise ChangeRefused(["The step to add this after is not in the workflow."])
    if any(s.id == added.id for s in steps):
        raise ChangeRefused(["That step was already added."])
    followers = [s for s in steps if added.after in s.needs]
    # On a branch that runs only sometimes, the new step runs only then too.
    conditions = {s.when for s in followers}
    when = conditions.pop() if len(conditions) == 1 else before.when
    new = _new_step(added, info, [added.after], when)
    out: list[Step] = []
    for step in steps:
        if step in followers:
            needs = [added.id if n == added.after else n for n in step.needs]
            step = step.model_copy(update={"needs": needs})
        out.append(step)
        if step.id == added.after:
            out.append(new)
    return out


def _remove(steps: list[Step], step_id: str) -> list[Step]:
    """Take a step out: whatever followed it now follows what it followed."""
    gone = next(s for s in steps if s.id == step_id)
    out = []
    for step in steps:
        if step.id == step_id:
            continue
        if step_id in step.needs:
            needs = [n for need in step.needs for n in (gone.needs if need == step_id else [need])]
            step = step.model_copy(update={"needs": list(dict.fromkeys(needs))})
        out.append(step)
    return out


def _decisions(steps: list[Step]) -> dict[str, Step]:
    """Steps where a person decides, without their order and reminder times."""
    return {
        s.id: s.model_copy(update={"needs": [], "sla": None})
        for s in steps
        if s.kind == "human" and not s.id.startswith(ADDED_PREFIX)
    }


def apply_changes(
    live: WorkflowDefinition, changes: Changes, info: WorkflowInfo, version: int
) -> WorkflowDefinition:
    """The next version of `live`, or ChangeRefused with everything that is wrong."""
    if not info.editable:
        raise ChangeRefused([info.why_locked or "This workflow cannot be edited."])
    steps = live.flat_steps()
    by_id = {s.id: s for s in steps}
    problems: list[str] = []

    for step_id in changes.removed:
        if step_id not in by_id:
            problems.append("A step to take out is no longer in the workflow.")
        elif reason := lock_reason(by_id[step_id], info):
            title = step_info(live.name, by_id[step_id]).title
            problems.append(f"“{title}” cannot be taken out. {reason}")
    for step_id in changes.settings:
        if step_id not in by_id:
            problems.append("A step you changed is no longer in the workflow.")
        elif not can_remind(by_id[step_id]):
            title = step_info(live.name, by_id[step_id]).title
            problems.append(f"“{title}” has no reminder to change.")
    if problems:
        raise ChangeRefused(problems)

    steps = [
        _with_settings(s, changes.settings[s.id]) if s.id in changes.settings else s for s in steps
    ]
    for added in changes.added:
        try:
            steps = _insert(steps, added, info)
        except ChangeRefused as exc:
            problems += exc.problems
    for step_id in dict.fromkeys(changes.removed):
        steps = _remove(steps, step_id)

    if not steps:
        raise ChangeRefused(["A workflow needs at least one step."])
    built = live.model_copy(update={"version": version, "steps": steps})
    for step, fact in missing_facts(built):
        title = step_info(live.name, step).title
        label = info.labels.get(fact, fact.replace("_", " "))
        problems.append(f"“{title}” needs “{label}”, which no step before it provides.")
    if _decisions(steps) != _decisions(live.flat_steps()):
        problems.append("A step where a person decides was changed. Those stay as they are.")
    if problems:
        raise ChangeRefused(list(dict.fromkeys(problems)))
    return parse_definition(to_yaml(built))


def to_yaml(wf: WorkflowDefinition) -> str:
    """The definition as YAML the registry stores."""
    data = wf.model_dump(mode="json", exclude_defaults=True)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


def _times(step: Step) -> str:
    remind, tell = reminders(step)
    parts = [f"remind after {', '.join(map(str, remind))} hours" if remind else "no reminders"]
    if tell:
        parts.append(f"tell someone after {tell} hours")
    return ", ".join(parts)


def describe_added(added: AddedStep, info: WorkflowInfo) -> str:
    """An added step in one sentence."""
    if added.block == "wait":
        return f"wait {added.days} day{'' if added.days == 1 else 's'}"
    if added.block == "check":
        return f"{_CHECKERS.get(added.who or '', 'Someone')} checks: {added.text}"
    who = info.message_to.who if info.message_to else "someone"
    return f"send {who} a message: {added.text}"


def summarize(live: WorkflowDefinition, changes: Changes, info: WorkflowInfo) -> list[str]:
    """The changes in sentences, for the person who reviews them and for the audit log."""
    by_id = {s.id: s for s in live.flat_steps()}
    lines = []
    for step_id, new in changes.settings.items():
        if step := by_id.get(step_id):
            before, after = _times(step), _times(_with_settings(step, new))
            if before != after:
                lines.append(f"{step_info(live.name, step).title}: {after} (was {before})")
    for added in changes.added:
        after_step = by_id.get(added.after)
        place = step_info(live.name, after_step).title if after_step else "another new step"
        lines.append(f"New step after “{place}”: {describe_added(added, info)}")
    for step_id in dict.fromkeys(changes.removed):
        if step := by_id.get(step_id):
            lines.append(f"Taken out: {step_info(live.name, step).title}")
    return lines
