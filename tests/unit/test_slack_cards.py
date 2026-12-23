"""Slack Block Kit (PRD 16.2): approval cards, the reason modal and button values."""

from __future__ import annotations

import uuid

from relay.chat_apps.cards import Card
from relay.db import models as m
from relay.slack import cards

URL = "https://relay.test/inbox?task=t"


def _task(**packet: object) -> m.HumanTask:
    return m.HumanTask(
        id=uuid.uuid4(),
        kind=m.HumanTaskKind.CONFLICT,
        action="employee.verify",
        assignee_role="hr_ops",
        options=["override", "fail", "retry"],
        context_packet=dict(packet),
    )


def _card(task: m.HumanTask, title: str = "PAN", body: str = "Names differ") -> Card:
    return Card(str(task.id), title, body, tuple(task.options), URL)


def test_a_card_has_its_title_body_and_one_button_per_option() -> None:
    task = _task(analysis={"suggested_option": "retry"})
    blocks = cards.task_card(task, _card(task, body="Asha <!channel> & co"))
    assert blocks[0]["text"]["text"] == "PAN"
    assert blocks[1]["text"]["text"] == "Asha &lt;!channel&gt; &amp; co"
    buttons = blocks[-1]["elements"]
    assert [cards.parse_button_value(b["value"]) for b in buttons] == [
        (str(task.id), "override"), (str(task.id), "fail"), (str(task.id), "retry"),
    ]  # fmt: skip
    assert [b["style"] for b in buttons] == ["danger", "danger", "primary"]
    assert all(b["action_id"].startswith(cards.DECIDE_ACTION + ":") for b in buttons)


def test_a_card_decided_on_the_website_has_a_link_and_no_buttons() -> None:
    blocks = cards.task_card(_task(), Card("t", "A pay decision is waiting", "Private.", (), URL))
    assert URL in str(blocks) and all(b["type"] != "actions" for b in blocks)


def test_long_text_is_cut_to_slack_limits() -> None:
    task = _task()
    blocks = cards.task_card(task, _card(task, "x" * 400, "y" * 5000))
    assert len(blocks[0]["text"]["text"]) <= 150
    assert len(blocks[1]["text"]["text"]) <= 2900


def test_reason_modal_carries_the_task_and_option_back() -> None:
    view = cards.reason_modal("t-1", "override", "Conflict")
    assert view["callback_id"] == cards.REASON_VIEW
    assert cards.parse_button_value(view["private_metadata"]) == ("t-1", "override")
    assert view["blocks"][1]["block_id"] == cards.REASON_BLOCK


def test_decided_card_replaces_the_buttons() -> None:
    blocks = cards.decided_card_from_title("Conflict", "*Override* by Asha")
    assert all(b["type"] != "actions" for b in blocks)
    assert "Override" in str(blocks)
