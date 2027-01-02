// The console's contract with the Relay API (PRD 16.1). Metric names match relay/core/cost/metrics.py.

export type RunStatus = "running" | "paused" | "waiting" | "completed" | "failed" | "cancelled";

export type StepKind = "rule" | "connector" | "skill" | "human" | "wait" | "parallel";

export type StepStatus =
  | "PENDING"
  | "READY"
  | "RUNNING"
  | "SUCCEEDED"
  | "WAITING_HUMAN"
  | "WAITING_TIMER"
  | "RETRY_SCHEDULED"
  | "PARKED"
  | "FAILED"
  | "PAUSED"
  | "SKIPPED";

export type TaskKind =
  | "reserved_decision"
  | "approval"
  | "conflict"
  | "exception"
  | "low_confidence"
  | "outage"
  | "route_only";

export type TaskStatus = "open" | "claimed" | "decided" | "expired" | "cancelled";

export interface User {
  email: string;
  display_name: string;
  roles: string[];
}

export interface Session {
  token: string;
  user: User;
}

export interface WorkflowMetrics {
  completed_runs: number;
  steps_completed: number;
  subject_actions: number;
  step_automation_rate: number | null;
  straight_through_rate: number | null;
  human_escalation_rate: number | null;
  cycle_time_p50_seconds: number | null;
  cycle_time_p90_seconds: number | null;
  subject_wait_p50_seconds: number | null;
  variable_cost_inr: string;
  infra_alloc_inr: string;
  cost_per_workflow_inr: string | null;
  variable_cost_per_workflow_inr: string | null;
}

export interface MetricsSummary extends WorkflowMetrics {
  runs_by_status: Partial<Record<RunStatus, number>>;
  by_workflow: Record<string, WorkflowMetrics>;
  monthly_fixed_inr: string;
  monthly_projection_inr: string | null;
  projection_note: string;
}

export interface RunSummary {
  id: string;
  definition_name: string;
  definition_version: number;
  subject_label: string;
  status: RunStatus;
  started_at: string;
  completed_at: string | null;
  steps_total: number;
  steps_done: number;
  cost_inr: string;
  /** The run that started this one (a linked child run), if any. */
  parent_run_id?: string | null;
}

/** A run linked to another: the parent that started it, or a child it started. */
export interface RunLink {
  id: string;
  definition_name: string;
  status: RunStatus;
  subject_label: string;
}

export interface Step {
  step_id: string;
  kind: StepKind;
  status: StepStatus;
  needs: string[];
  attempt: number;
  human_touched: boolean;
  started_at: string | null;
  finished_at: string | null;
  cost_inr: string;
  action: string | null;
  decision: {
    effect: "ALLOW" | "REQUIRE_HUMAN" | "DENY";
    rule_ids: string[];
    policy_version: string;
    reason: string;
  } | null;
  model_id: string | null;
  prompt_version: string | null;
  error: string | null;
}

export interface TimelineEvent {
  seq: number;
  ts: string;
  actor_type: "human" | "agent" | "system";
  actor_id: string;
  action: string;
  effect: string | null;
  step_id: string | null;
  reasoning: string | null;
}

export interface RunDetail extends RunSummary {
  steps: Step[];
  timeline: TimelineEvent[];
  parent?: RunLink | null;
  children?: RunLink[];
}

export type EvaluationVerdict = "pass" | "needs_review";
export type CheckResult = "pass" | "fail" | "not_applicable";
export type ReviewOutcome = "no_problem" | "problem_found";

/** How Relay handled one finished run. It never judges the person. */
export interface RunEvaluation {
  run_id: string;
  verdict: EvaluationVerdict;
  checks: { check: string; result: CheckResult; note: string; reasons: string[] }[];
  /** Passed, and picked for a person to check the AI's work. */
  sampled: boolean;
  awaiting_review: boolean;
  evaluated_at: string;
  evaluator_version: number;
  settings_version: number;
  review_outcome: ReviewOutcome | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface EvaluationRow {
  run_id: string;
  definition_name: string;
  subject_label: string;
  verdict: EvaluationVerdict;
  sampled: boolean;
  failed_checks: string[];
  evaluated_at: string;
}

export interface EvaluationTotals {
  evaluated: number;
  passed: number;
  needs_review: number;
  awaiting_review: number;
  problems_found: number;
  failed_checks: Record<string, number>;
}

export interface EvaluationSummary extends EvaluationTotals {
  by_workflow: Record<string, EvaluationTotals>;
  ai_sample_percent: number;
}

/** Extra fields a decision may carry, checked per action by the API (issue #69). */
export type DecisionOutput = Record<string, string | boolean>;

export interface HumanTask {
  id: string;
  run_id: string | null;
  step_id: string | null;
  kind: TaskKind;
  action: string;
  title: string;
  assignee_role: string;
  status: TaskStatus;
  options: string[];
  sla_due_at: string | null;
  context_packet: {
    summary: string;
    /** The summary is the analyst's reading, not a recorded fact. */
    from_analysis?: boolean;
    likely_cause?: string | null;
    suggested_option?: string | null;
    facts: Record<string, string>;
    rule?: string | null;
  };
  decision: string | null;
  reason: string | null;
}

export interface PolicyPackSummary {
  pack: string;
  version: number;
  owner: string;
  activated_by: string | null;
  activated_at: string | null;
}

export interface PolicyPack extends PolicyPackSummary {
  content: string;
  draft: string | null;
  draft_tests: string | null;
  history: { version: number; activated_by: string | null; activated_at: string | null }[];
}

export interface PolicyTestResult {
  name: string;
  passed: boolean;
  detail: string | null;
}

export type KillScope = "global" | "workflow" | "step" | "skill" | "connector";

export interface KillSwitch {
  scope: KillScope;
  target: string;
  active: boolean;
  set_by: string;
  set_at: string;
  note: string | null;
}

export interface ConnectorHealth {
  connector: string;
  healthy: boolean;
  status_code: number | null;
  latency_ms: number | null;
  detail: string | null;
}

export type FaultMode = "503" | "timeout" | "timeout_after_commit" | "slow" | "duplicate_on_retry";

export interface FaultRule {
  id: string;
  system: string;
  op: string;
  fault: FaultMode;
  remaining: number | null;
}

export interface AuditEvent {
  id: string;
  seq: number;
  ts: string;
  actor_type: "human" | "agent" | "system";
  actor_id: string;
  on_behalf_of: string | null;
  action: string;
  run_id: string | null;
  effect: string | null;
  workflow_def_version: string | null;
  policy_version: string | null;
  skill_version: string | null;
  prompt_version: string | null;
  model_id: string | null;
  input_hash: string | null;
  reasoning: string | null;
  prev_hash: string;
  hash: string;
}

export interface ModelPayload {
  id: string;
  direction: "out" | "in";
  masked_text: string;
  provider: string;
  model_id: string | null;
  region: string | null;
  token_count: number;
}

export interface AuditEventDetail extends AuditEvent {
  payload: ModelPayload | null;
}

export interface AuditFilters {
  actor?: string;
  action?: string;
  run_id?: string;
  effect?: string;
  before_seq?: number;
}

export interface VerifyResult {
  ok: boolean;
  checked: number;
  first_bad_seq: number | null;
  problem: string | null;
}

export type DefinitionStatus = "draft" | "active" | "retired";

export interface Definition {
  name: string;
  version: number;
  status: DefinitionStatus;
  content_hash: string;
  activated_by: string | null;
  activated_at: string | null;
}

export type EmployeeState = "pre_hire" | "onboarding" | "active" | "notice" | "exited";

export interface EmployeeSummary {
  id: string;
  full_name: string;
  employee_code: string | null;
  state: EmployeeState;
  role_title: string | null;
  department: string | null;
  /** Set once a resignation is accepted (exit). */
  last_working_day?: string | null;
}

export interface EmployeeRecord extends EmployeeSummary {
  lifecycle: { id: string; event_type: string; at: string }[];
  documents: { id: string; category: string; retention_until: string | null }[];
  consents: { purpose_id: string; notice_version: string; withdrawn_at: string | null }[];
  data_requests: { id: string; type: string; status: string; run_id?: string | null }[];
  /** This employee's runs: onboarding, probation review, exit. */
  runs?: RunLink[];
}

export type DocumentStatus = "verified" | "being_checked" | "needs_a_look" | "not_received";

/** Where one joiner document stands. `id` is null when nothing was received. */
export interface DocumentCheck {
  id: string | null;
  category: string;
  status: DocumentStatus;
  can_open: boolean;
}

export type OfferStatus = "awaiting_approval" | "approved" | "rejected" | "not_approved";

/** Someone who accepted an offer, before and after onboarding starts. */
export interface Hire {
  candidate_ref: string;
  full_name: string;
  role_title: string | null;
  department: string | null;
  grade: string;
  joining_date: string;
  offer_status: OfferStatus;
  /** Only for people who may approve offers. */
  annual_ctc_inr: number | null;
  run_id: string | null;
}

export interface NewHire {
  full_name: string;
  personal_email: string;
  role_title: string;
  grade: string;
  manager_code: string;
  joining_date: string;
  annual_ctc_inr: number;
  /** The hiring application this offer comes from, if any. */
  application_ref?: string;
}

export interface HireManager {
  employee_code: string;
  full_name: string;
  department: string | null;
  location: string | null;
}

export interface Resignation {
  employee_code: string;
  resignation_date: string;
  requested_last_day: string;
  reason: string;
  buyout_requested: boolean;
  subject_label: string;
}

export type DataRequestType = "access" | "correction" | "erasure";

/** A DPDP request: HR sees everyone's, anyone else only their own. */
export interface DataRequest {
  id: string;
  type: DataRequestType;
  status: string;
  run_id: string | null;
  person_name: string;
  created_at: string;
}

export interface ChatReply {
  intent: string;
  reply: string;
  citations: { id: string; title: string; source: string }[];
  routed_to_hr: boolean;
}

export interface UploadResult {
  documents: { id: string; category: string }[];
  resumed: boolean;
}

export type AgentId = "folio" | "gauge" | "quill" | "dispatch" | "tempo";

export interface Agent {
  id: AgentId;
  name: string;
  skill: string;
  does: string;
  how: string;
  never_sees: string;
}

/** Counted from real steps over the last 7 days. */
export interface AgentActivity {
  agent: AgentId;
  working: number;
  done: number;
  last: string | null;
  last_at: string | null;
}

/** One step in plain words. `agent` is null when a person has it, and `role` says who. */
export interface WorkflowStep {
  id: string;
  title: string;
  does: string;
  agent: AgentId | null;
  role: string | null;
  needs: string[];
  sees: string[];
  not_shown: string[];
  passes_on: string[];
  remind_after_hours: number[];
  escalate_after_hours: number | null;
  can_remind: boolean;
  can_remove: boolean;
  locked_because: string | null;
  /** Later steps that have to go first before this one can be taken out. */
  used_by: string[];
  added_by_hr: boolean;
}

export interface StepSettings {
  remind_after_hours?: number[] | null;
  escalate_after_hours?: number | null;
}

export type AddedStep = { id: string; after: string } & (
  | { block: "wait"; days: number }
  | { block: "check"; who: "hr_ops" | "manager"; text: string }
  | { block: "message"; text: string }
);

/** Everything HR changed, compared with the live version. */
export interface WorkflowChanges {
  settings: Record<string, StepSettings>;
  removed: string[];
  added: AddedStep[];
}

export interface WorkflowRow {
  name: string;
  label: string;
  description: string | null;
  version: number;
  version_label: string;
  editable: boolean;
  why_locked: string | null;
  has_draft: boolean;
  steps: number;
  people_steps: number;
}

export interface WorkflowDraft {
  changes: WorkflowChanges;
  base_version: number;
  updated_by: string;
  summary: string[];
  problems: string[];
}

export interface WorkflowVersion {
  version: number;
  label: string;
  live: boolean;
  activated_by: string | null;
  activated_at: string | null;
}

export interface WorkflowDetail extends WorkflowRow {
  step_list: WorkflowStep[];
  message_to: string | null;
  draft: WorkflowDraft | null;
  versions: WorkflowVersion[];
}

export interface WorkflowCheck {
  ready: boolean;
  summary: string[];
  problems: string[];
}

export type Importance = "high" | "medium" | "low";

export type HiringStage =
  | "reading"
  | "shortlist"
  | "interview"
  | "final_choice"
  | "offer"
  | "offer_sent"
  | "declined"
  | "stuck";

export interface NewJob {
  title: string;
  department: string;
  location: string;
  manager_user_id: string;
  requirements: { text: string; importance: Importance; must_have: boolean }[];
}

export interface Job extends Omit<NewJob, "manager_user_id" | "requirements"> {
  ref: string;
  manager_name: string;
  open: boolean;
  requirements: { id: string; text: string; importance: Importance; must_have: boolean }[];
  applicants: number;
  stages: Partial<Record<HiringStage, number>>;
}

/** `score` is null while it is hidden from the reader or not ready. */
export interface Applicant {
  ref: string;
  name: string;
  job_ref: string;
  job_title: string;
  applied_at: string;
  stage: HiringStage;
  score: number | null;
  not_shown: string[];
  run_id: string | null;
}

export interface Proof {
  text: string;
  importance: Importance;
  must_have: boolean;
  level: "clear" | "some" | "none";
  quote: string | null;
}

export interface HiringStep {
  id: string;
  title: string;
  does: string;
  agent: AgentId | null;
  role: string | null;
  status: StepStatus;
  finished_at: string | null;
  sees: string[];
  passes_on: string[];
}

export interface HiringDecision {
  title: string;
  by: string;
  option: string;
  reason: string | null;
  notes: string | null;
  at: string | null;
}

export interface ApplicantPage extends Applicant {
  email: string | null;
  manager_name: string;
  resume: string | null;
  /** The same text as the agents got it, with personal details hidden. */
  resume_seen: string | null;
  score_hidden: boolean;
  proof: Proof[];
  interview: string | null;
  steps: HiringStep[];
  decisions: HiringDecision[];
  open_task_id: string | null;
  hire_ref: string | null;
}

export interface NewApplicant {
  full_name: string;
  email: string;
  consent: boolean;
  resume_text?: string;
  resume?: File;
}

export interface Company {
  profile: {
    legal_name: string;
    short_name: string;
    tagline: string;
    about: string;
    founded: number;
    fictional: boolean;
    website: string;
    offices: { city: string; note: string }[];
    working_week: { days: string; hours: string; timezone: string };
    values: string[];
    grades: Record<string, string>;
  };
  headcount: number;
  departments: Record<string, number>;
  roles: { name: string; roles: string[]; decides: string[] }[];
  org_chart: { department: string; head: string; head_title: string; location: string; members: string[] }[];
  employees: {
    employee_code: string;
    name: string;
    job_title: string;
    department: string;
    grade: string;
    location: string;
    joined: string;
    reports_to: string | null;
  }[];
  policies: { id: string; title: string; owner: string; used_by: string[]; text: string }[];
  systems: { name: string; operations: string[] }[];
}

export type ChatAppName = "slack" | "discord" | "whatsapp";

export interface ChatApp {
  app: ChatAppName;
  /** Relay has the keys this app needs. */
  ready: boolean;
  linked: boolean;
  open_url: string | null;
}

/** Sent from the chat app to connect it. Whoever sends it is connected as the signed-in person. */
export interface ChatLinkCode {
  code: string;
  expires_at: string;
  open_url: string | null;
}

export interface TeamMember {
  email: string;
  display_name: string;
  roles: string[];
  joined: boolean;
  you: boolean;
}

/** A one-time token for /join. Shown once, never stored. */
export interface JoinLink {
  email: string;
  token: string;
}

export interface MyOnboarding {
  role_title: string | null;
  department: string | null;
  joining_date: string | null;
  stages: { label: string; status: "done" | "now" | "later" }[];
  todo: "documents" | "policies" | null;
  employee_code: string | null;
  roles: string[];
}

export type ImportKind = "employees" | "leave" | "new_hires" | "applicants";

/** What HR changed by hand, per file: header -> field, or "" to leave the column out. */
export type ImportChoices = Record<string, { kind?: ImportKind; columns?: Record<string, string> }>;

export interface ImportTotals {
  employees: number;
  leave_balances: number;
  new_hires: number;
  applicants: number;
  sign_ins: number;
}

export interface ImportTable {
  source: string;
  kind: ImportKind | null;
  columns: { header: string; field: string | null }[];
  missing: string[];
  rows: number;
  new: number;
  already: number;
  skipped: number;
}

export interface ImportCheck {
  /** Importing needs this back, so what is saved is what was checked. */
  fingerprint: string;
  ready: boolean;
  totals: ImportTotals;
  tables: ImportTable[];
  issues: { source: string; row: number | null; who: string; level: "skipped" | "note"; message: string }[];
  issues_total: number;
  left_out: { name: string; why: string }[];
  kinds: { name: ImportKind; label: string; fields: { name: string; label: string; required: boolean }[] }[];
}

export interface ImportResult {
  totals: ImportTotals;
  not_started: string[];
}

export interface RelayApi {
  agents(): Promise<Agent[]>;
  agentActivity(): Promise<AgentActivity[]>;
  workflows(): Promise<WorkflowRow[]>;
  workflow(name: string): Promise<WorkflowDetail>;
  saveWorkflowDraft(name: string, changes: WorkflowChanges): Promise<WorkflowCheck>;
  discardWorkflowDraft(name: string): Promise<void>;
  checkWorkflow(name: string): Promise<WorkflowCheck>;
  activateWorkflow(name: string): Promise<WorkflowVersion>;
  rollbackWorkflow(name: string, version: number): Promise<WorkflowVersion>;
  jobs(): Promise<Job[]>;
  jobManagers(): Promise<{ id: string; name: string }[]>;
  createJob(job: NewJob): Promise<Job>;
  applicants(jobRef?: string, search?: string): Promise<Applicant[]>;
  applicant(ref: string): Promise<ApplicantPage>;
  addApplicant(jobRef: string, applicant: NewApplicant): Promise<Applicant>;
  company(): Promise<Company>;
  /** True when this client serves fixtures, so the UI can say the numbers are not measured. */
  readonly isDemoData: boolean;
  demoUsers(): Promise<User[]>;
  login(email: string, accessCode?: string): Promise<Session>;
  metrics(workflow?: string): Promise<MetricsSummary>;
  runs(status?: RunStatus, workflow?: string): Promise<RunSummary[]>;
  run(id: string): Promise<RunDetail>;
  /** Null until the run has ended and been evaluated. */
  evaluation(runId: string): Promise<RunEvaluation | null>;
  reviewEvaluation(runId: string, outcome: ReviewOutcome): Promise<RunEvaluation>;
  evaluationSummary(): Promise<EvaluationSummary>;
  evaluationsAwaitingReview(): Promise<EvaluationRow[]>;
  tasks(): Promise<HumanTask[]>;
  decideTask(id: string, option: string, reason: string, output?: DecisionOutput): Promise<HumanTask>;
  policies(): Promise<PolicyPackSummary[]>;
  policy(pack: string): Promise<PolicyPack>;
  saveDraft(pack: string, content: string, tests?: string | null): Promise<void>;
  testPolicy(pack: string): Promise<PolicyTestResult[]>;
  activatePolicy(pack: string): Promise<PolicyPackSummary>;
  killSwitches(): Promise<KillSwitch[]>;
  setKillSwitch(scope: KillScope, target: string, active: boolean, note?: string): Promise<KillSwitch>;
  connectorHealth(): Promise<ConnectorHealth[]>;
  faults(): Promise<FaultRule[]>;
  addFault(system: string, fault: FaultMode): Promise<FaultRule>;
  clearFaults(): Promise<void>;
  auditEvents(filters: AuditFilters): Promise<AuditEvent[]>;
  auditEvent(id: string): Promise<AuditEventDetail>;
  verifyAudit(): Promise<VerifyResult>;
  definitions(): Promise<Definition[]>;
  employees(): Promise<EmployeeSummary[]>;
  employee(id: string): Promise<EmployeeRecord>;
  /** `can_manage`: may also renew links and take access away. */
  team(): Promise<{ members: TeamMember[]; roles: string[]; can_manage: boolean }>;
  inviteMember(person: { name: string; email: string; role: string }): Promise<JoinLink>;
  memberLink(email: string): Promise<JoinLink>;
  removeMember(email: string): Promise<void>;
  /** Sign in with a one-time link. */
  join(token: string): Promise<Session>;
  joinerLink(candidateRef: string): Promise<JoinLink>;
  myOnboarding(): Promise<MyOnboarding>;
  myOnboardingLink(): Promise<{ todo: "documents" | "policies"; token: string }>;
  employeeDocuments(employeeId: string): Promise<DocumentCheck[]>;
  runDocuments(runId: string): Promise<DocumentCheck[]>;
  /** The uploaded file. The server records who opened it. */
  openDocument(id: string): Promise<Blob>;
  acknowledgePolicies(token: string, policies: string[]): Promise<void>;
  /** Say what an import would do. Saves nothing. */
  checkImport(files: File[], choices: ImportChoices, agreed: boolean): Promise<ImportCheck>;
  runImport(files: File[], choices: ImportChoices, agreed: boolean, fingerprint: string): Promise<ImportResult>;
  hires(): Promise<Hire[]>;
  hireManagers(): Promise<HireManager[]>;
  createHire(hire: NewHire): Promise<Hire>;
  startOnboarding(candidateRef: string): Promise<{ run_id: string }>;
  startExit(resignation: Resignation): Promise<{ run_ids: string[] }>;
  dataRequests(): Promise<DataRequest[]>;
  raiseDataRequest(type: DataRequestType, details?: string): Promise<{ id: string; run_id: string | null }>;
  chatApps(): Promise<ChatApp[]>;
  createChatLinkCode(app: ChatAppName): Promise<ChatLinkCode>;
  disconnectChatApp(app: ChatAppName): Promise<void>;
  chat(text: string, confidential?: boolean): Promise<ChatReply>;
  uploadDocuments(
    token: string,
    files: { category: string; file: File }[],
    consents: string[],
  ): Promise<UploadResult>;
}
