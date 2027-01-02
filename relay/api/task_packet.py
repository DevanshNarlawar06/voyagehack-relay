"""Turn the packet the engine stored on a task into what a person reads before deciding (#90).

The engine records raw facts: `reason`, `analysis`, `attributes`, `context_N`. Only named fields are
read here, never the packet as a whole, because it can hold ciphertext (`proposed.sealed`).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from relay.api.schemas import ChoiceOut, ContextPacketOut, InputOption, InputOut
from relay.core.engine.sealed import is_sealed
from relay.core.policy.evaluate import ALLOWED, RESERVED
from relay.db import models as m
from relay.rules.it import format_inr

NO_SUMMARY = "No summary was recorded for this task."
_CONTEXT_PREFIX = "context_"
_TITLES = {
    "hr.check": "A check in the workflow",
    "hiring.offer.approve": "Approve or refuse this offer",
    "chat.question": "Answer a question from chat",
    "assets.laptop.allocate": "Approve a laptop above the normal limit",
    "documents.extract": "Check what was read from the documents",
    "employee.verify": "Check the joiner's details",
    "sla.escalation": "This is overdue",
    "run.follow_up": "This run stopped: tidy up what it left",
    "hiring.candidate.shortlist_decision": "Decide whether to meet this applicant",
    "hiring.interview.record": "Add your interview notes",
    "hiring.final_decision": "Make the final choice",
}


def _analysis(packet: Mapping[str, Any]) -> Mapping[str, Any]:
    analysis = packet.get("analysis")
    return analysis if isinstance(analysis, Mapping) else {}


def suggested_option(packet: Mapping[str, Any]) -> str | None:
    """The option the analyst or the engine suggests, if any."""
    suggested = _analysis(packet).get("suggested_option") or packet.get("suggested_option")
    return str(suggested) if suggested else None


def _humanize(name: str) -> str:
    return name.replace(".", " ").replace("_", " ").strip().capitalize()


def _display(value: Any) -> str | None:
    """A value a person can read, or None for one that should not be shown."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str | int | float):
        return str(value)
    return None


def _flatten(values: Mapping[str, Any], prefix: str = "") -> Iterator[tuple[str, str]]:
    for key, value in values.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping) and not is_sealed(value):
            yield from _flatten(value, f"{name} ")
        elif (shown := _display(value)) is not None:
            yield _humanize(name), shown


def _context_facts(packet: Mapping[str, Any], names: Sequence[str]) -> Iterator[tuple[str, str]]:
    keys = [k for k in packet if k.startswith(_CONTEXT_PREFIX)]
    for key in sorted(keys, key=lambda k: int(k[len(_CONTEXT_PREFIX) :])):
        index = int(key[len(_CONTEXT_PREFIX) :])
        shown = _display(packet[key])
        if shown is None:
            continue
        label = names[index].removeprefix("ctx.") if index < len(names) else None
        if label and label.startswith('"'):  # HR's own words, in a check they added
            label = "What to check"
        yield (_humanize(label) if label else f"Detail {index + 1}"), shown


def _facts(packet: Mapping[str, Any], names: Sequence[str]) -> dict[str, str]:
    facts: dict[str, str] = {}
    stored = packet.get("facts")
    if isinstance(stored, Mapping):
        facts.update({str(k): _plain(v) for k, v in stored.items() if v is not None})
    fields = packet.get("fields")
    if isinstance(fields, list) and fields:
        facts["What does not match"] = ", ".join(_FIELDS.get(str(f), str(f)) for f in fields)
    for key in ("candidate_ref", "attempts", "confidence"):
        if (shown := _display(packet.get(key))) is not None:
            facts[_humanize(key)] = shown
    attributes = packet.get("attributes")
    if isinstance(attributes, Mapping):
        facts.update(_flatten(attributes))
    proposed = packet.get("proposed")
    # `fields` is masked for people; its sibling `sealed` is ciphertext and is never read.
    if isinstance(proposed, Mapping) and isinstance(proposed.get("fields"), Mapping):
        facts.update(_flatten(proposed["fields"]))
    facts.update(_context_facts(packet, names))
    if facts.get("Amount inr", "").isdigit():
        facts["Amount inr"] = format_inr(int(facts["Amount inr"]))
    return {plain_name(k): v for k, v in facts.items() if k not in _INTERNAL}


def _plain(value: Any) -> str:
    return ("Yes" if value else "No") if isinstance(value, bool) else str(value)


# Words for what the engine calls things. Internal counters are left out.
_INTERNAL = {"Attempts", "Step", "Workflow"}
_WORDS = {
    "Candidate ref": "Candidate number",
    "Amount inr": "Price",
    "Ctc matches offer": "Pay matches the approved offer",
    "Confidence": "How sure Relay is",
}
_FIELDS = {
    "pan.name": "name on the PAN card",
    "aadhaar.name": "name on the Aadhaar card",
    "bank_proof.name": "name on the bank proof",
    "dob": "date of birth",
    "pan.surname_initial": "letter for the surname in the PAN",
    "joining_date": "joining date",
    "employment": "an employment record that is still open",
}


def plain_name(label: str) -> str:
    """A fact's label as a person would say it."""
    return _WORDS.get(label, label)


def show_value(label: str, value: Any) -> str:
    """A revealed value as text. Whole numbers here are amounts of money."""
    return format_inr(value) if isinstance(value, int) else str(value)


# Labels and effects for options a workflow does not word itself.
_CHOICES: dict[str, tuple[str, str]] = {
    "approve": ("Approve", "Relay goes on with it."),
    "reject": ("Refuse", "It does not go ahead. Someone is asked to sort out what happens next."),
    "retry": (
        "Try again",
        "Relay does this step again. It checks first that it was not already done.",
    ),
    "override": (
        "Go on without it",
        "The step counts as settled by you, and your reason is recorded.",
    ),
    "fail": ("Stop this run", "Ends the run. Someone is asked to tidy up what was already done."),
    "accept": ("Accept what was found", "Relay uses it as it is, marked as accepted by you."),
    "chase": ("Remind them", "Sends another reminder and keeps waiting."),
    "restart": ("Start again", "Starts a new run. What was already set up is found, not repeated."),
    "close": ("Close it", "Nothing more happens. Your reason is recorded."),
    "done": ("Done", "Closes this task."),
    "acknowledged": ("Mark as handled", "Closes this task. Relay does not send a reply for you."),
}


def choices(task: m.HumanTask) -> list[ChoiceOut]:
    """Each option with its words, what it does, and whether it needs a reason."""
    from relay.api.task_decisions import reason_required

    packet = task.context_packet or {}
    worded = packet.get("choices")
    worded = worded if isinstance(worded, Mapping) else {}
    found = []
    for option in task.options or []:
        label, effect = _CHOICES.get(option, (_humanize(option), None))
        own = worded.get(option) or {}
        if task.action == "hiring.offer.approve":
            effect = {
                "approve": "HR can start onboarding with exactly this pay.",
                "reject": "Onboarding can't start. HR can prepare a new offer.",
            }.get(option, effect)
        found.append(
            ChoiceOut(
                option=option,
                label=str(own.get("label") or label),
                effect=own.get("effect") or effect,
                needs_reason=reason_required(task, option),
            )
        )
    return found


_DETAIL_LABELS = {
    "pan": "PAN number",
    "bank_account": "Bank account number",
    "ifsc": "Bank IFSC code",
    "aadhaar_last4": "Last four digits of Aadhaar",
    "dob": "Date of birth",
}
_CORRECTABLE = [
    InputOption(value="full_name", label="Name"),
    InputOption(value="phone", label="Phone"),
    InputOption(value="email", label="Personal email"),
    InputOption(value="dob", label="Date of birth"),
]


def inputs(task: m.HumanTask) -> list[InputOut]:
    """What a person can, or must, fill in with each option."""
    packet = task.context_packet or {}
    found: list[InputOut] = []
    pick = packet.get("pick")
    if "choose_another" in task.options and isinstance(pick, Mapping):
        options = [InputOption(**c) for c in pick["choices"]]
        found.append(
            InputOut(name="value", label=str(pick["label"]), type="choice",
                     for_option="choose_another", required=True, choices=options)
        )  # fmt: skip
    if task.action == "employee.verify" and "override" in task.options:
        missing = packet.get("missing") or []
        found += [
            InputOut(name=name, label=label, type="date" if name == "dob" else "text",
                     for_option="override", required=True, help="Type it from the document.")
            for name, label in _DETAIL_LABELS.items()
            if label in missing
        ]  # fmt: skip
    if task.action == "employment.probation.confirm" and "extend" in task.options:
        found.append(
            InputOut(name="extend_until", label="New end date", type="date",
                     for_option="extend", required=True)
        )  # fmt: skip
    if task.action == "data_request.correction.decide":
        said = (packet.get("facts") or {}).get("To correct")
        if said == "Something else":
            found += [
                InputOut(name="field", label="What Relay should change", type="choice",
                         for_option="approve", choices=_CORRECTABLE,
                         help="Leave empty if it is something else. You then get a task to do it by hand."),
                InputOut(name="new_value", label="New value", for_option="approve",
                         help="For a date of birth, write year-month-day."),
            ]  # fmt: skip
    return found


def _rule(packet: Mapping[str, Any]) -> str | None:
    rule_ids = packet.get("rule_ids")
    if isinstance(rule_ids, list) and rule_ids:
        return ", ".join(str(r) for r in rule_ids)
    rule = packet.get("rule")
    return str(rule) if rule else None


def describe(task: m.HumanTask, context_names: Sequence[str]) -> tuple[str, ContextPacketOut]:
    """Return a task's title and packet. `context_names` are its step's `context_from` expressions."""
    packet = task.context_packet or {}
    analysis = _analysis(packet)
    recorded = packet.get("summary") or packet.get("reason") or packet.get("policy_reason")
    help_text = packet.get("help")
    # Written for the log: true of every step like it, so it explains nothing to a person.
    if recorded == ALLOWED or (help_text and RESERVED in str(recorded)):
        recorded = None
    # A problem Relay found itself says exactly what is wrong. Nothing needs guessing.
    known = bool(packet.get("problem")) and bool(recorded)
    if known:
        analysis = {}
    summary = analysis.get("summary") or recorded or help_text or NO_SUMMARY
    facts = {name: value for name, value in _facts(packet, context_names).items() if value != ""}
    if analysis.get("summary") and recorded and str(recorded) not in str(summary):
        facts["Recorded reason"] = str(recorded)
    title = (
        packet.get("title")
        or _TITLES.get(task.action)
        or f"{_humanize(task.kind.value)}: {_humanize(task.action).lower()}"
    )
    return str(title), ContextPacketOut(
        summary=str(summary),
        from_analysis=bool(analysis.get("summary")),
        likely_cause=None if known else analysis.get("likely_cause") or packet.get("likely_cause"),
        suggested_option=suggested_option(packet),
        facts=facts,
        rule=_rule(packet),
        help=packet.get("help"),
        missing=[str(x) for x in packet.get("missing") or []],
        hidden_facts=list(packet.get("sealed_facts") or {}),
        choices=choices(task),
        inputs=inputs(task),
    )
