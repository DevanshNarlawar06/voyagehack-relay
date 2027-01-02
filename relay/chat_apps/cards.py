"""What a task looks like in Discord and WhatsApp, and which tasks may be decided there.

Decisions about hiring, employment, pay, personal data and confidential reports are made on the
website: a chat message only says that one is waiting, with no name and no details. Anything Relay
cannot place is treated as sensitive.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from relay.api import views
from relay.api.schemas import TaskOut
from relay.core.policy import PolicyService
from relay.core.policy.matching import matches_any
from relay.core.registry.store import DefinitionStore
from relay.db import models as m
from relay.models.pii_gateway import PiiGateway, PiiVault

# First match wins, so the reader learns what kind of decision it is and nothing more.
WEBSITE_ONLY: tuple[tuple[tuple[str, ...], str], ...] = (
    (("posh.*", "grievance.*", "whistleblower.*"), "Something confidential is waiting for you"),
    (("hiring.*",), "A hiring decision is waiting for you"),
    (
        ("employment.*", "performance.*", "employee.exit"),
        "An employment decision is waiting for you",
    ),
    (("comp.*", "payroll.*", "statutory.*"), "A pay decision is waiting for you"),
    (("data_request.*",), "A personal data request is waiting for you"),
)
_OTHER_SENSITIVE = "A decision is waiting for you"
_ESCALATION = "sla.escalation"
_TOKEN = re.compile(r"<[A-Z_]+_\d+>")
_MAX_FACTS = 6
_SHORT_FORMS = {"pan", "dob", "ifsc", "uan", "esi", "pf", "id"}
_MAX_VALUE = 160


@dataclass(frozen=True)
class Card:
    """One task, ready to be drawn by an app. No options means it is decided on the website."""

    task_id: str
    title: str
    body: str
    options: tuple[str, ...]
    url: str
    about: str = ""  # whose task it is; empty when that must not be said

    @property
    def heading(self) -> str:
        """The title with the person's name, for when the body is no longer shown."""
        return f"{self.title}: {self.about}" if self.about else self.title


def label(option: str) -> str:
    """An option as a person reads it."""
    return option.replace("_", " ").capitalize()


def _field(name: str) -> str:
    """A record field such as `pan.name` as a person reads it."""
    words = re.split(r"[._]", name)
    return " ".join(w.upper() if w in _SHORT_FORMS else w for w in words)


def _title(task: m.HumanTask, title: str, step_id: str | None) -> str:
    """The task's own title, or a plain one where Relay only has internal names."""
    if not title.endswith(f": {task.action.replace('_', ' ').replace('.', ' ')}"):
        return title
    if task.kind is m.HumanTaskKind.CONFLICT:
        return "Documents and record don't match"
    return f"Needs a decision: {label(step_id).lower()}" if step_id else "Needs a decision"


def _without_form(task: TaskOut) -> tuple[str, ...]:
    """The options that need nothing filled in. The others are on the website, which the card links."""
    needs = {field.for_option for field in task.context_packet.inputs if field.required}
    return tuple(option for option in task.options if option not in needs)


class Cards:
    """Turns tasks into cards."""

    def __init__(self, policy: PolicyService, console_url: str, gateway: PiiGateway) -> None:
        """Bind the policy packs, the console's address and the masker."""
        self._policy, self._console, self._gateway = policy, console_url.rstrip("/"), gateway
        self._definitions = DefinitionStore()

    def task_url(self, task: m.HumanTask) -> str:
        """The task in the console's inbox."""
        return f"{self._console}/inbox?task={task.id}"

    def actions_of(self, session: Session, step_run: m.StepRun | None) -> list[str] | None:
        """The action of the step behind a task, or None if it cannot be found."""
        if step_run is None:
            return []
        run = session.get(m.WorkflowRun, step_run.run_id)
        if run is None:
            return None
        try:
            wf = self._definitions.get(session, run.definition_name, run.definition_version)
            return [wf.step(step_run.step_id).action]
        except (KeyError, ValueError):
            return None

    def website_only(self, session: Session, task: m.HumanTask) -> str | None:
        """Why a task must be decided on the website, as a neutral title, or None if it need not."""
        step_run = session.get(m.StepRun, task.step_run_id) if task.step_run_id else None
        behind = self.actions_of(session, step_run)
        if behind is None:
            return _OTHER_SENSITIVE
        # An overdue or failed step is judged by what the step does, not by the problem with it.
        actions = [a for a in (task.action, *behind) if a != _ESCALATION]
        for patterns, title in WEBSITE_ONLY:
            if any(matches_any(patterns, action) for action in actions):
                return title
        reserved = self._policy.policies(session).reserved_approver
        if task.kind in (m.HumanTaskKind.RESERVED_DECISION, m.HumanTaskKind.ROUTE_ONLY) or any(
            reserved(action) for action in actions
        ):
            return _OTHER_SENSITIVE
        return None

    def card(self, session: Session, task: m.HumanTask) -> Card:
        """The card for one task."""
        neutral = self.website_only(session, task)
        if neutral is not None:
            return Card(
                str(task.id),
                neutral,
                "For privacy, the details and the decision are on the Relay website.",
                (),
                self.task_url(task),
            )
        step_run = session.get(m.StepRun, task.step_run_id) if task.step_run_id else None
        step_id = step_run.step_id if step_run else None
        shown = views.task_out(session, task, step_id)
        packet = shown.context_packet
        run = session.get(m.WorkflowRun, task.run_id) if task.run_id else None
        about = self._hide(views.subject_label(run)) if run is not None else ""
        lines = [f"About: {about}"] if about else []
        lines.append(packet.summary)
        if packet.likely_cause:
            lines.append(f"Likely cause: {packet.likely_cause}")
        if packet.suggested_option:
            lines.append(f"Suggested: {label(packet.suggested_option)}")
        lines += [f"{k}: {v[:_MAX_VALUE]}" for k, v in list(packet.facts.items())[:_MAX_FACTS]]
        return Card(
            str(task.id),
            self._hide(_title(task, shown.title, step_id)),
            self._hide(self._plain("\n".join(lines), task, step_id)),
            _without_form(shown),
            self.task_url(task),
            about,
        )

    @staticmethod
    def _plain(text: str, task: m.HumanTask, step_id: str | None) -> str:
        """Swap the names Relay uses inside for ones people use."""
        if step_id:
            text = re.sub(rf"\b{re.escape(step_id)}\b", f'"{label(step_id)}"', text)
        fields = (task.context_packet or {}).get("fields")
        for name in fields if isinstance(fields, list) else []:
            text = re.sub(rf"\b{re.escape(str(name))}\b", _field(str(name)), text)
        return text

    def _hide(self, text: str) -> str:
        """Remove identity numbers, contact details and the like before text leaves Relay."""
        return _TOKEN.sub("[hidden]", self._gateway.mask(text, PiiVault()).text)
