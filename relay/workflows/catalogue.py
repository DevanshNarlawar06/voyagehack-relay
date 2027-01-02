"""Plain words for workflows, steps and agents, read from `definitions/console/`.

Display only. What a step is given comes from the definition itself (its declared inputs), so the
"sees" lists shown to people cannot say something the engine does not do.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from relay.config import REPO_ROOT
from relay.core.dsl.model import Step

CONSOLE_DIR = REPO_ROOT / "definitions" / "console"
ADDED_PREFIX = "hr_"  # the ids of steps HR added in the console
_DAYS = re.compile(r"duration\('(\d+)h'\)")
_CTX = re.compile(r"\bctx\.([A-Za-z_]\w*)")
_BY_KIND = {"wait": "tempo", "connector": "dispatch", "rule": "gauge"}
_BY_SKILL = {"comms_drafter": "quill", "document_extractor": "folio", "resume_reader": "folio"}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AgentInfo(_Model):
    """One of the five agents, in plain words."""

    id: str
    name: str
    skill: str
    does: str
    how: str
    never_sees: str


class StepInfo(_Model):
    """What a step is called and what it does. `keep` is why HR cannot take it out."""

    title: str
    does: str = ""
    agent: str | None = None
    keep: str | None = None


class MessageTo(_Model):
    """Who an added message goes to: a CEL expression and the words for it."""

    to: str
    who: str


class WorkflowInfo(_Model):
    """A workflow's words, and whether HR may edit it."""

    label: str
    editable: bool = False
    why_locked: str | None = None
    message_to: MessageTo | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    steps: dict[str, StepInfo] = Field(default_factory=dict)


def humanize(name: str) -> str:
    """`manager_name` -> `Manager name`."""
    return name.replace(".", " ").replace("_", " ").strip().capitalize()


@lru_cache(maxsize=4)
def load_agents(directory: Path = CONSOLE_DIR) -> tuple[AgentInfo, ...]:
    """The agents, in the order they are shown."""
    data = yaml.safe_load((directory / "agents.yaml").read_text(encoding="utf-8"))
    return tuple(AgentInfo.model_validate(a) for a in data["agents"])


@lru_cache(maxsize=4)
def load_workflows(directory: Path = CONSOLE_DIR) -> dict[str, WorkflowInfo]:
    """Workflow name -> its words."""
    data = yaml.safe_load((directory / "workflows.yaml").read_text(encoding="utf-8"))
    return {name: WorkflowInfo.model_validate(info) for name, info in data["workflows"].items()}


def workflow_info(name: str) -> WorkflowInfo:
    """A workflow's words. One nobody described yet is shown by name and cannot be edited."""
    return load_workflows().get(name) or WorkflowInfo(
        label=humanize(name), why_locked="This workflow has not been set up for editing."
    )


def _added_info(step: Step) -> StepInfo:
    """The words for a step HR added: what kind it is, and the text they wrote."""
    if step.kind == "wait":
        found = _DAYS.search(step.until or "")
        days = int(found[1]) // 24 if found else 0
        return StepInfo(
            title="Wait", does=f"Waits {days} day{'' if days == 1 else 's'} before going on."
        )
    if step.task:
        return StepInfo(title="Extra check", does=json.loads(step.task.context_from[0]))
    return StepInfo(title="Send a message", does=json.loads(step.inputs["body"]))


def step_info(workflow: str, step: Step) -> StepInfo:
    """A step's words, falling back to its id and to what HR wrote for a step they added."""
    if step.id.startswith(ADDED_PREFIX):
        return _added_info(step)
    return workflow_info(workflow).steps.get(step.id) or StepInfo(title=humanize(step.id))


def agent_of(workflow: str, step: Step) -> str | None:
    """The agent that has this step, or None when a person decides it."""
    if step.kind == "human":
        return None
    override = step_info(workflow, step).agent
    if override:
        return override
    if step.kind == "skill":
        return _BY_SKILL.get(step.uses or "", "gauge")
    return _BY_KIND[step.kind]


def expressions(step: Step) -> list[str]:
    """Every CEL expression a step reads facts through."""
    found = [*step.inputs.values(), *step.attributes.values()]
    found += [e for e in (step.when, step.until) if e]
    if step.task:
        found += [*step.task.context_from, *filter(None, [step.task.assignee_user])]
        found += step.task.facts.values()
    if step.confirm:
        found += [*step.confirm.inputs.values(), *step.confirm.equals.values()]
    return found


def reads(exprs: list[str]) -> list[str]:
    """The ctx facts named in some expressions, in order, once each."""
    return list(dict.fromkeys(key for expr in exprs for key in _CTX.findall(expr)))


def given(step: Step) -> list[str]:
    """The ctx facts a step is handed to work with. For a person: what the task shows them."""
    if step.task:
        return reads([*step.task.context_from, *step.task.facts.values()])
    return reads(list(step.inputs.values()))
