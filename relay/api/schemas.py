"""Request and response bodies. These mirror `web/lib/types.ts`, the console's contract."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from relay.core.audit.writer import VERSION_FIELDS, recorded_version
from relay.db.models import AuditEvent
from relay.rules.details import check_detail


class UserOut(BaseModel):
    """A person, without anything sensitive."""

    model_config = ConfigDict(from_attributes=True)

    email: str
    display_name: str
    roles: list[str]


class LoginIn(BaseModel):
    """Demo sign-in picks a seeded user. A public demo also asks for its shared access code."""

    email: str
    access_code: str = Field(default="", max_length=200)


class SessionOut(BaseModel):
    """A signed-in session."""

    token: str
    user: UserOut


class RunOut(BaseModel):
    """One row of the runs table."""

    id: UUID
    definition_name: str
    definition_version: int
    subject_label: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    steps_total: int
    steps_done: int
    cost_inr: Decimal
    parent_run_id: UUID | None = None

    @field_serializer("cost_inr")
    def _money(self, value: Decimal) -> str:
        return f"{value:.4f}"


class StepDecisionOut(BaseModel):
    """Why the policy engine let a step run, or did not."""

    effect: str
    rule_ids: list[str]
    policy_version: str
    reason: str


class StepOut(BaseModel):
    """One node of the run graph, with what explains it."""

    step_id: str
    kind: str
    status: str
    needs: list[str]
    attempt: int
    human_touched: bool
    started_at: datetime | None
    finished_at: datetime | None
    cost_inr: Decimal
    action: str | None
    decision: StepDecisionOut | None
    model_id: str | None
    prompt_version: str | None
    error: str | None

    @field_serializer("cost_inr")
    def _money(self, value: Decimal) -> str:
        return f"{value:.4f}"


class TimelineEventOut(BaseModel):
    """One audit event on a run."""

    seq: int
    ts: datetime
    actor_type: str
    actor_id: str
    action: str
    effect: str | None
    step_id: str | None
    reasoning: str | None


class RunLinkOut(BaseModel):
    """A linked run: the parent that started this one, or a child it started."""

    id: UUID
    definition_name: str
    status: str
    subject_label: str


class RunDetailOut(RunOut):
    """A run with its graph and timeline, and the runs linked to it."""

    steps: list[StepOut]
    timeline: list[TimelineEventOut]
    parent: RunLinkOut | None = None
    children: list[RunLinkOut] = Field(default_factory=list)


class ChoiceOut(BaseModel):
    """One option on a task, in plain words."""

    option: str
    label: str
    effect: str | None = None  # what happens if you choose it
    needs_reason: bool = False


class InputOption(BaseModel):
    """A value to choose from."""

    value: str
    label: str


class InputOut(BaseModel):
    """Something a person fills in with an option."""

    name: str
    label: str
    type: Literal["text", "date", "checkbox", "choice"] = "text"
    for_option: str
    required: bool = False
    help: str | None = None
    choices: list[InputOption] = Field(default_factory=list)


class ContextPacketOut(BaseModel):
    """What a person needs to make a decision."""

    summary: str
    from_analysis: bool = False  # the summary is the analyst's reading, not a recorded fact
    likely_cause: str | None = None
    suggested_option: str | None = None
    facts: dict[str, str] = Field(default_factory=dict)
    rule: str | None = None
    help: str | None = None
    missing: list[str] = Field(default_factory=list)
    hidden_facts: list[str] = Field(default_factory=list)  # shown on request, which is recorded
    choices: list[ChoiceOut] = Field(default_factory=list)
    inputs: list[InputOut] = Field(default_factory=list)


class NextStepOut(BaseModel):
    """What happened after a decision, and who has the work now."""

    summary: str
    waiting_on: str | None = None  # a role, when another person has to act
    run_status: str | None = None
    settled: bool = False  # Relay has done everything the decision asked for


class TaskOut(BaseModel):
    """A human task."""

    id: UUID
    run_id: UUID | None
    step_id: str | None
    kind: str
    action: str
    title: str
    assignee_role: str
    status: str
    options: list[str]
    sla_due_at: datetime | None
    context_packet: ContextPacketOut
    decision: str | None
    reason: str | None
    subject: str | None = None  # who it is about; never set for a confidential report
    workflow: str | None = None
    created_at: datetime | None = None
    decided_at: datetime | None = None
    may_open_run: bool = False


class DecideIn(BaseModel):
    """A person's decision. Whether `reason` is required depends on the option chosen."""

    option: str
    reason: str = ""
    output: dict[str, Any] = Field(default_factory=dict)  # what an override supplies


class PolicySummaryOut(BaseModel):
    """A policy pack in the list."""

    pack: str
    version: int
    owner: str
    activated_by: str | None
    activated_at: datetime | None


class PolicyHistoryOut(BaseModel):
    """One stored version of a pack."""

    version: int
    activated_by: str | None
    activated_at: datetime | None


class PolicyOut(PolicySummaryOut):
    """A pack with its source, the current draft and its history."""

    content: str
    draft: str | None
    draft_tests: str | None
    history: list[PolicyHistoryOut]


class DraftIn(BaseModel):
    """An edited pack, and optionally its edited test cases."""

    content: str = Field(min_length=1)
    tests: str | None = None


class TestResultOut(BaseModel):
    """One policy test case."""

    __test__ = False  # not a pytest class

    name: str
    passed: bool
    detail: str | None


class RollbackIn(BaseModel):
    """Which stored version to make active again."""

    version: int = Field(ge=1)


class KillSwitchIn(BaseModel):
    """Set or release a kill switch."""

    scope: Literal["global", "workflow", "step", "skill", "connector"]
    target: str = "*"
    active: bool
    note: str | None = None


class KillSwitchOut(BaseModel):
    """A kill switch's state."""

    model_config = ConfigDict(from_attributes=True)

    scope: str
    target: str
    active: bool
    set_by: str
    set_at: datetime
    note: str | None


class FaultIn(BaseModel):
    """Start injecting a fault into a mock system."""

    system: str
    fault: Literal["503", "timeout", "timeout_after_commit", "slow", "duplicate_on_retry"]


class AuditEventOut(BaseModel):
    """One audit event, everything explainability needs (PRD 16.3)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    seq: int
    ts: datetime
    actor_type: str
    actor_id: str
    on_behalf_of: str | None
    action: str
    subject_type: str | None
    subject_id: str | None
    run_id: UUID | None
    step_run_id: UUID | None
    effect: str | None
    workflow_def_version: str | None
    policy_version: str | None
    skill_version: str | None
    prompt_version: str | None
    model_id: str | None
    input_hash: str | None
    masked_payload_ref: UUID | None
    reasoning: str | None
    data: dict[str, Any]
    prev_hash: str
    hash: str

    @model_validator(mode="before")
    @classmethod
    def _versions_of_early_events(cls, value: Any) -> Any:
        """Show the versions of events written before they had their own columns."""
        if not isinstance(value, AuditEvent):
            return value
        fields = {name: getattr(value, name) for name in AuditEventOut.model_fields}
        return fields | {name: recorded_version(value, name) for name in VERSION_FIELDS}


class ModelPayloadOut(BaseModel):
    """What actually left our infrastructure, byte for byte, always masked."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    direction: str
    masked_text: str
    provider: str
    model_id: str | None
    region: str | None
    token_count: int


class AuditEventDetailOut(AuditEventOut):
    """An audit event plus the payload it links to."""

    payload: ModelPayloadOut | None


class DefinitionOut(BaseModel):
    """A workflow definition in the registry."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    version: int
    status: str
    content_hash: str
    activated_by: str | None
    activated_at: datetime | None


class EventIn(BaseModel):
    """A domain event, for example `candidate.offer_accepted`."""

    event: str = Field(min_length=1)
    subject_id: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    event_id: str | None = Field(default=None, min_length=1, max_length=200)
    """The sender's id for this delivery. Sending it again returns the first answer."""


class CancelIn(BaseModel):
    """Why a run is being cancelled."""

    reason: str = "Cancelled from the console"


class EventOut(BaseModel):
    """The runs for an event. `existing` are those that were there before it."""

    run_ids: list[UUID]
    existing: list[UUID] = Field(default_factory=list)


class EmployeeOut(BaseModel):
    """One row of the employees list. No 🔒 field appears in any employee response."""

    id: UUID
    full_name: str
    employee_code: str | None
    state: str
    role_title: str | None
    department: str | None
    last_working_day: date | None = None


class LifecycleOut(BaseModel):
    """One lifecycle event."""

    id: UUID
    event_type: str
    at: datetime


class DocumentOut(BaseModel):
    """That a document exists, never what it says."""

    id: UUID
    category: str
    retention_until: date | None


class ConsentOut(BaseModel):
    """One consent."""

    purpose_id: str
    notice_version: str
    withdrawn_at: datetime | None


class EmployeeRequestOut(BaseModel):
    """One DPDP request on an employee's record."""

    id: UUID
    type: str
    status: str
    run_id: UUID | None = None


class EmployeeDetailOut(EmployeeOut):
    """An employee's record."""

    lifecycle: list[LifecycleOut]
    documents: list[DocumentOut]
    consents: list[ConsentOut]
    data_requests: list[EmployeeRequestOut]
    runs: list[RunLinkOut] = Field(default_factory=list)


class DataRequestIn(BaseModel):
    """A DPDP request from the signed-in person about their own data."""

    type: Literal["access", "correction", "erasure"]
    details: str | None = Field(default=None, max_length=1000)
    field: Literal["full_name", "phone", "email", "dob"] | None = None
    new_value: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _correction_says_what(self) -> DataRequestIn:
        """A correction must say what to correct, or HR Ops would decide blind."""
        self.details = (self.details or "").strip() or None
        self.new_value = (self.new_value or "").strip() or None
        if self.type != "correction" and (self.field or self.new_value):
            raise ValueError("only a correction takes a new value")
        if bool(self.field) != bool(self.new_value):
            raise ValueError("say which detail is wrong and what it should be")
        if self.field and self.new_value:
            check_detail(self.field, self.new_value)
            self.details = self.details or "See the new value"
        if self.type == "correction" and self.details is None:
            raise ValueError("say what should be corrected")
        return self


class DataRequestOut(BaseModel):
    """A DPDP request's state."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    status: str
    run_id: UUID | None


class DataRequestRowOut(DataRequestOut):
    """A DPDP request in a list: whose it is and when it was raised."""

    person_name: str
    created_at: datetime
