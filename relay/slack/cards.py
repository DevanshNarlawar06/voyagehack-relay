"""Block Kit for Slack (PRD 16.2): approval cards, the reason modal and plain replies.

Pure functions over Relay rows, so they are tested without Slack. Values in a button carry only
the task id and option; who may decide is checked again when the click arrives.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from relay.chat_apps.cards import Card
from relay.db import models as m

DECIDE_ACTION = "relay_decide"
REASON_VIEW = "relay_reason"
REASON_BLOCK = "reason"
REASON_INPUT = "reason_text"
_DANGER = ("reject", "override", "fail", "refer")


def _text(value: str, limit: int = 2900) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def button_value(task_id: str, option: str) -> str:
    """What a button carries back: the task and the option, nothing else."""
    return json.dumps({"task_id": task_id, "option": option})


def parse_button_value(value: str) -> tuple[str, str]:
    """Read a button's value back into (task_id, option)."""
    data = json.loads(value)
    return str(data["task_id"]), str(data["option"])


def task_card(task: m.HumanTask, card: Card) -> list[dict[str, Any]]:
    """One task: title, body and one button per option, or a link if it is decided on the website."""
    body = escape(card.body) if card.options else f"{escape(card.body)}\n{card.url}"
    blocks: list[dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": _text(card.title, 150)}},
        {"type": "section", "text": {"type": "mrkdwn", "text": _text(body)}},
    ]
    return blocks + _buttons(task, card.options)


def escape(text: str) -> str:
    """Stop a name or note from turning into a Slack link or mention."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _buttons(task: m.HumanTask, options: tuple[str, ...]) -> list[dict[str, Any]]:
    analysis = (task.context_packet or {}).get("analysis")
    suggested = analysis.get("suggested_option") if isinstance(analysis, Mapping) else None
    buttons: list[dict[str, Any]] = []
    for option in options:
        button: dict[str, Any] = {
            "type": "button",
            "action_id": f"{DECIDE_ACTION}:{option}",
            "text": {"type": "plain_text", "text": option.replace("_", " ").capitalize()},
            "value": button_value(str(task.id), option),
        }
        if any(word in option for word in _DANGER):
            button["style"] = "danger"
        elif option == suggested or len(options) == 1:
            button["style"] = "primary"
        buttons.append(button)
    if not buttons:
        return []
    return [{"type": "actions", "block_id": f"task:{task.id}", "elements": buttons}]


def reason_modal(task_id: str, option: str, title: str) -> dict[str, Any]:
    """The modal that asks why, for a reject, an override or going against the suggestion."""
    return {
        "type": "modal",
        "callback_id": REASON_VIEW,
        "private_metadata": button_value(task_id, option),
        "title": {"type": "plain_text", "text": "Give a reason"},
        "submit": {"type": "plain_text", "text": option.replace("_", " ").capitalize()},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": _text(title)}},
            {
                "type": "input",
                "block_id": REASON_BLOCK,
                "label": {"type": "plain_text", "text": "Reason"},
                "element": {
                    "type": "plain_text_input",
                    "action_id": REASON_INPUT,
                    "multiline": True,
                },
            },
        ],
    }


def decided_card_from_title(title: str, outcome: str) -> list[dict[str, Any]]:
    """The card after a decision: same title, the buttons replaced by what happened."""
    return [
        {"type": "header", "text": {"type": "plain_text", "text": _text(title, 150)}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": _text(outcome, 1900)}]},
    ]
