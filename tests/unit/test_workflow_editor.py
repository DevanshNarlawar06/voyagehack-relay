"""HR's workflow edits: what they may change, and that people's decisions always stay."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from relay.config import REPO_ROOT
from relay.core.dsl.model import WorkflowDefinition, parse_definition
from relay.core.policy import cel
from relay.core.policy.packs import load_dir
from relay.core.policy.service import DEFAULT_POLICY_DIR
from relay.core.registry.validate import validate_definition
from relay.workflows import catalogue, editor
from relay.workflows.editor import AddedStep, ChangeRefused, Changes, StepSettings

POLICIES, _ = load_dir(DEFAULT_POLICY_DIR)
SHIPPED = {
    (wf.name, wf.version): wf
    for wf in (
        parse_definition(p.read_text(encoding="utf-8"))
        for p in (REPO_ROOT / "definitions" / "workflows").glob("*.yaml")
    )
}
LATEST = {name: max(v for n, v in SHIPPED if n == name) for name, _ in SHIPPED}
ONBOARDING = SHIPPED["onboarding", LATEST["onboarding"]]
EXIT = SHIPPED["exit", LATEST["exit"]]
HIRING = SHIPPED["hiring", LATEST["hiring"]]


def _apply(wf: WorkflowDefinition, changes: Changes) -> WorkflowDefinition:
    built = editor.apply_changes(wf, changes, catalogue.workflow_info(wf.name), 1001)
    assert validate_definition(built, POLICIES) == []
    return built


def _refused(wf: WorkflowDefinition, changes: Changes) -> str:
    with pytest.raises(ChangeRefused) as caught:
        editor.apply_changes(wf, changes, catalogue.workflow_info(wf.name), 1001)
    return " ".join(caught.value.problems)


@pytest.mark.parametrize("key", sorted(SHIPPED))
def test_every_shipped_workflow_reads_only_facts_an_earlier_step_provides(
    key: tuple[str, int],
) -> None:
    assert editor.missing_facts(SHIPPED[key]) == []


@pytest.mark.parametrize("name", sorted(LATEST))
def test_every_live_workflow_and_step_has_plain_words(name: str) -> None:
    info = catalogue.load_workflows()[name]
    steps = {s.id for s in SHIPPED[name, LATEST[name]].flat_steps()}
    assert steps == set(info.steps)


@pytest.mark.parametrize("name", sorted(LATEST))
def test_people_have_the_human_steps_and_agents_have_the_rest(name: str) -> None:
    agents = {a.id for a in catalogue.load_agents()}
    assert len(agents) == 5
    for step in SHIPPED[name, LATEST[name]].flat_steps():
        agent = catalogue.agent_of(name, step)
        assert (agent is None) == (step.kind == "human")
        assert agent is None or agent in agents


def test_flattening_keeps_the_same_steps_and_order() -> None:
    built = _apply(ONBOARDING, Changes(settings={"await_documents": StepSettings()}))
    assert built.flat_steps() == ONBOARDING.flat_steps()
    assert built.on_complete == ONBOARDING.on_complete and built.trigger == ONBOARDING.trigger


def test_reminder_times_change_and_nothing_else() -> None:
    new = StepSettings(remind_after_hours=[48, 12], escalate_after_hours=96)
    step = _apply(ONBOARDING, Changes(settings={"await_documents": new})).step("await_documents")
    assert step.sla is not None
    assert step.sla.remind_at == ["12h", "48h"] and step.sla.escalate_after == "96h"
    before = ONBOARDING.step("await_documents")
    assert step.model_copy(update={"sla": None}) == before.model_copy(update={"sla": None})


def test_a_reminder_can_be_added_to_a_decision_without_changing_who_decides() -> None:
    new = StepSettings(remind_after_hours=[24], escalate_after_hours=72)
    step = _apply(EXIT, Changes(settings={"accept_resignation": new})).step("accept_resignation")
    assert step.sla is not None and step.sla.escalate_to == "hr_ops"
    assert step.task == EXIT.step("accept_resignation").task


@pytest.mark.parametrize(
    ("wf", "step_id", "why"),
    [
        (EXIT, "accept_resignation", "A person has to decide"),
        (EXIT, "fnf_signoff", "A person has to decide"),
        (EXIT, "send_relieving_letter", "must get this letter"),
        (ONBOARDING, "cross_check", "“Note when documents were checked” records"),
        (ONBOARDING, "setup_payroll", "has to be paid"),
        (ONBOARDING, "record_verification", "The law"),
        (ONBOARDING, "extract_documents", "“Compare the details” uses what this step passes on"),
        (HIRING, "write_invite", "“Send the invite” uses what this step passes on"),
    ],
)
def test_steps_that_must_stay_cannot_be_taken_out(
    wf: WorkflowDefinition, step_id: str, why: str
) -> None:
    assert why in _refused(wf, Changes(removed=[step_id]))


def test_every_decision_in_every_workflow_is_locked() -> None:
    for wf in SHIPPED.values():
        for step in wf.flat_steps():
            if step.kind == "human":
                assert editor.lock_reason(step, catalogue.workflow_info(wf.name), wf)


def test_an_optional_step_can_go_and_its_followers_move_up() -> None:
    built = _apply(ONBOARDING, Changes(removed=["draft_manager_brief", "notify_manager"]))
    assert "notify_manager" not in {s.id for s in built.flat_steps()}
    assert "assign_buddy" in built.step("readiness_gate").needs


def test_taking_out_a_step_others_read_from_is_explained() -> None:
    problem = _refused(ONBOARDING, Changes(removed=["draft_manager_brief"]))
    assert problem == (
        "“Write the welcome note” cannot be taken out while"
        " “Send the welcome note” uses “Welcome note” from it."
    )


def test_every_step_that_stays_says_why() -> None:
    for name, version in LATEST.items():
        info, wf = catalogue.workflow_info(name), SHIPPED[name, version]
        if info.editable:
            reasons = {s.id: editor.lock_reason(s, info, wf) for s in wf.flat_steps()}
            assert "The rest of the workflow depends on this step." not in reasons.values()


def test_every_step_offered_for_removal_can_really_go() -> None:
    """Alone, or with the later steps it says have to go first."""
    for name, version in LATEST.items():
        info, wf = catalogue.workflow_info(name), SHIPPED[name, version]
        if not info.editable:
            continue
        for step in wf.flat_steps():
            if editor.lock_reason(step, info, wf) is None:
                users = [s.id for s, _ in editor.used_by(wf, step.id)]
                built = _apply(wf, Changes(removed=[step.id, *users]))
                assert step.id not in {s.id for s in built.flat_steps()}


def test_a_reserved_step_is_locked_even_if_it_looks_optional() -> None:
    step = ONBOARDING.step("notify_manager")
    for action in ("comp.salary.change", "posh.case.route"):
        reserved = step.model_copy(update={"id": "hr_x", "action": action})
        reason = editor.lock_reason(reserved, catalogue.workflow_info("onboarding"), ONBOARDING)
        assert reason == "This is reserved for a named person."


def test_added_steps_sit_between_a_step_and_what_followed_it() -> None:
    text = 'Bring your "ID" card.\nSee you: शुभकामनाएँ 🎉 \\ done'
    built = _apply(
        ONBOARDING,
        Changes(
            added=[
                AddedStep(id="hr_note", block="message", after="activate_employee_id", text=text),
                AddedStep(id="hr_pause", block="wait", after="hr_note", days=2),
                AddedStep(
                    id="hr_look", block="check", after="hr_pause", who="hr_ops", text="Seat ready?"
                ),
            ]
        ),
    )
    assert built.step("hr_note").needs == ["activate_employee_id"]
    assert built.step("hr_look").needs == ["hr_pause"]
    assert built.step("assign_buddy").needs == ["hr_look"]
    assert cel.evaluate_py(built.step("hr_note").inputs["body"], {}) == text
    until = built.step("hr_pause").until
    assert until is not None
    said = {
        i: catalogue.step_info(ONBOARDING.name, built.step(i))
        for i in ("hr_note", "hr_pause", "hr_look")
    }
    assert (said["hr_note"].title, said["hr_note"].does) == ("Send a message", text)
    assert (said["hr_pause"].title, said["hr_pause"].does) == (
        "Wait",
        "Waits 2 days before going on.",
    )
    assert (said["hr_look"].title, said["hr_look"].does) == ("Extra check", "Seat ready?")
    now = {"now": "2026-11-09T09:00:00+00:00"}
    assert cel.evaluate_py(until, now) == "2026-11-11T09:00:00+00:00"


def test_an_added_step_follows_the_condition_of_its_branch() -> None:
    check = AddedStep(
        id="hr_look", block="check", after="find_payroll_record", who="hr_ops", text="Dues?"
    )
    built = _apply(EXIT, Changes(added=[check]))
    assert built.step("hr_look").when == EXIT.step("notify_payroll_exit").when


def test_a_step_hr_added_can_be_taken_out_again() -> None:
    pause = AddedStep(id="hr_pause", block="wait", after="cross_check", days=1)
    built = _apply(ONBOARDING, Changes(added=[pause]))
    undone = _apply(built, Changes(removed=["hr_pause"]))
    assert undone.step("activate_employee_id").needs == ["cross_check"]


@pytest.mark.parametrize(
    ("added", "problem"),
    [
        ({"block": "wait"}, "how many days"),
        ({"block": "message", "text": " "}, "Write what"),
        ({"block": "check", "text": "Look"}, "Choose who"),
        ({"block": "wait", "days": 1, "after": "nowhere"}, "not in the workflow"),
        ({"block": "message", "text": "Hi", "after": "create_prehire"}, ""),
    ],
)
def test_incomplete_added_steps_are_refused(added: dict[str, object], problem: str) -> None:
    step = AddedStep.model_validate({"id": "hr_x", "after": "cross_check", **added})
    if problem:
        assert problem in _refused(ONBOARDING, Changes(added=[step]))
    else:
        _apply(ONBOARDING, Changes(added=[step]))


def test_a_message_needs_to_know_who_it_goes_to() -> None:
    note = AddedStep(id="hr_x", block="message", after="route_resignation", text="Hi")
    _apply(EXIT, Changes(added=[note]))
    probation = SHIPPED["onboarding_probation", 1]
    note = note.model_copy(update={"after": "wait_for_probation_end"})
    assert "nobody to send" in _refused(probation, Changes(added=[note]))


def test_a_step_cannot_be_added_twice_or_pose_as_a_shipped_one() -> None:
    pause = AddedStep(id="hr_pause", block="wait", after="cross_check", days=1)
    assert "already added" in _refused(ONBOARDING, Changes(added=[pause, pause]))
    with pytest.raises(ValueError):
        AddedStep(id="cross_check", block="wait", after="cross_check", days=1)


def test_a_workflow_the_law_sets_cannot_be_edited() -> None:
    wf = SHIPPED["retention_sweeper", 1]
    assert "law" in _refused(wf, Changes(removed=["purge_documents"]))


def test_the_last_check_catches_a_changed_decision(monkeypatch: pytest.MonkeyPatch) -> None:
    """Even if the lock rule were wrong, a missing decision is refused."""
    unlocked: Callable[..., None] = lambda step, info, wf: None  # noqa: E731
    monkeypatch.setattr(editor, "lock_reason", unlocked)
    probation = SHIPPED["onboarding_probation", 1]
    changes = Changes(removed=["probation_confirmation"])
    assert "where a person decides" in _refused(probation, changes)


def test_changes_are_summed_up_in_sentences() -> None:
    changes = Changes(
        settings={"await_documents": StepSettings(remind_after_hours=[12])},
        removed=["exit_survey", "notify_manager"],
        added=[AddedStep(id="hr_pause", block="wait", after="cross_check", days=1)],
    )
    lines = editor.summarize(ONBOARDING, changes, catalogue.workflow_info("onboarding"))
    assert lines == [
        "Wait for documents: remind after 12 hours, tell someone after 72 hours"
        " (was remind after 24, 48 hours, tell someone after 72 hours)",
        "New step after “Compare the details”: wait 1 day",
        "Taken out: Send the welcome note",
    ]
