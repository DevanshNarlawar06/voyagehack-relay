// Chooses the data source. Fixtures are the default only until the API (#16) exists; set
// NEXT_PUBLIC_RELAY_API_URL to use the real backend. The shell shows a banner in fixtures mode.
import { createFixtureApi } from "@/lib/fixtures";
import type {
  Agent,
  AgentActivity,
  Applicant,
  ApplicantPage,
  Company,
  Job,
  WorkflowCheck,
  WorkflowDetail,
  WorkflowRow,
  WorkflowVersion,
  DataRequest,
  DocumentCheck,
  AuditEvent,
  ChatApp,
  ChatLinkCode,
  ChatReply,
  UploadResult,
  AuditEventDetail,
  ConnectorHealth,
  Definition,
  EmployeeRecord,
  EmployeeSummary,
  EvaluationRow,
  EvaluationSummary,
  FaultMode,
  FaultRule,
  Hire,
  HireManager,
  HumanTask,
  ImportCheck,
  ImportChoices,
  ImportResult,
  KillScope,
  KillSwitch,
  MetricsSummary,
  PolicyPack,
  PolicyPackSummary,
  PolicyTestResult,
  RelayApi,
  RunDetail,
  RunEvaluation,
  RunSummary,
  Session,
  User,
  VerifyResult,
} from "@/lib/types";

const TOKEN_KEY = "relay.session";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export function storedSession(): Session | null {
  try {
    const raw = window.localStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function storeSession(session: Session | null): void {
  try {
    if (session) window.localStorage.setItem(TOKEN_KEY, JSON.stringify(session));
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Without storage the session lasts only as long as the page.
  }
}

function createHttpApi(baseUrl: string): RelayApi {
  async function send(path: string, init?: RequestInit): Promise<Response> {
    // A form sets its own content type, with the boundary in it.
    const json = !(init?.body instanceof FormData);
    const token = storedSession()?.token;
    let response: Response;
    try {
      response = await fetch(`${baseUrl}/api/v1${path}`, {
        ...init,
        headers: {
          ...(json ? { "Content-Type": "application/json" } : {}),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...init?.headers,
        },
      });
    } catch {
      throw new ApiError("The Relay API cannot be reached.", 0);
    }
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
      throw new ApiError(detail, response.status);
    }
    return response;
  }
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await send(path, init);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }
  const post = <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: JSON.stringify(body ?? {}) });
  const upload = <T>(path: string, files: File[], choices: ImportChoices, agreed: boolean, fingerprint?: string) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    form.append("choices", JSON.stringify(choices));
    form.append("agreed", String(agreed));
    if (fingerprint) form.append("fingerprint", fingerprint);
    return request<T>(path, { method: "POST", body: form });
  };
  const workflow = (name: string) => `/workflows/${encodeURIComponent(name)}`;

  return {
    isDemoData: false,
    agents: () => request<Agent[]>("/agents"),
    agentActivity: () => request<AgentActivity[]>("/agents/activity"),
    workflows: () => request<WorkflowRow[]>("/workflows"),
    workflow: (name) => request<WorkflowDetail>(workflow(name)),
    saveWorkflowDraft: (name, changes) =>
      request<WorkflowCheck>(`${workflow(name)}/draft`, { method: "PUT", body: JSON.stringify(changes) }),
    discardWorkflowDraft: (name) => request<void>(`${workflow(name)}/draft`, { method: "DELETE" }),
    checkWorkflow: (name) => post<WorkflowCheck>(`${workflow(name)}/check`),
    activateWorkflow: (name) => post<WorkflowVersion>(`${workflow(name)}/activate`),
    rollbackWorkflow: (name, version) => post<WorkflowVersion>(`${workflow(name)}/rollback`, { version }),
    jobs: () => request<Job[]>("/jobs"),
    jobManagers: () => request<{ id: string; name: string }[]>("/jobs/managers"),
    createJob: (job) => post<Job>("/jobs", job),
    applicants: (jobRef, search) => {
      const query = new URLSearchParams();
      if (jobRef) query.set("job_ref", jobRef);
      if (search) query.set("q", search);
      const qs = query.toString();
      return request<Applicant[]>(`/applications${qs ? `?${qs}` : ""}`);
    },
    applicant: (ref) => request<ApplicantPage>(`/applications/${encodeURIComponent(ref)}`),
    addApplicant: (jobRef, applicant) => {
      const form = new FormData();
      form.append("full_name", applicant.full_name);
      form.append("email", applicant.email);
      form.append("consent", String(applicant.consent));
      if (applicant.resume) form.append("resume", applicant.resume);
      else form.append("resume_text", applicant.resume_text ?? "");
      return request<Applicant>(`/jobs/${encodeURIComponent(jobRef)}/applications`, { method: "POST", body: form });
    },
    company: () => request<Company>("/company"),
    demoUsers: () => request<User[]>("/auth/demo-users"),
    login: (email, accessCode) =>
      post<Session>("/auth/demo-login", { email, access_code: accessCode ?? "" }),
    metrics: (workflow) =>
      request<MetricsSummary>(
        `/metrics/summary${workflow ? `?workflow=${encodeURIComponent(workflow)}` : ""}`,
      ),
    runs: (status, workflow) => {
      const query = new URLSearchParams();
      if (status) query.set("status", status);
      if (workflow) query.set("workflow", workflow);
      const qs = query.toString();
      return request<RunSummary[]>(`/runs${qs ? `?${qs}` : ""}`);
    },
    run: (id) => request<RunDetail>(`/runs/${encodeURIComponent(id)}`),
    evaluation: (runId) => request<RunEvaluation | null>(`/runs/${encodeURIComponent(runId)}/evaluation`),
    reviewEvaluation: (runId, outcome) =>
      post<RunEvaluation>(`/runs/${encodeURIComponent(runId)}/evaluation/review`, { outcome }),
    evaluationSummary: () => request<EvaluationSummary>("/evaluations/summary"),
    evaluationsAwaitingReview: () => request<EvaluationRow[]>("/evaluations/awaiting-review"),
    tasks: () => request<HumanTask[]>("/tasks?mine=true"),
    decideTask: (id, option, reason, output) =>
      post<HumanTask>(`/tasks/${encodeURIComponent(id)}/decide`, { option, reason, output: output ?? {} }),
    policies: () => request<PolicyPackSummary[]>("/policies"),
    policy: (pack) => request<PolicyPack>(`/policies/${encodeURIComponent(pack)}`),
    saveDraft: (pack, content, tests) =>
      request<void>(`/policies/${encodeURIComponent(pack)}/draft`, {
        method: "PUT",
        body: JSON.stringify({ content, tests: tests || null }),
      }),
    testPolicy: (pack) => post<PolicyTestResult[]>(`/policies/${encodeURIComponent(pack)}/test`),
    activatePolicy: (pack) =>
      post<PolicyPackSummary>(`/policies/${encodeURIComponent(pack)}/activate`),
    killSwitches: () => request<KillSwitch[]>("/kill-switches"),
    setKillSwitch: (scope: KillScope, target: string, active: boolean, note?: string) =>
      post<KillSwitch>("/kill-switches", { scope, target, active, note }),
    connectorHealth: () => request<ConnectorHealth[]>("/connectors/health"),
    faults: () => request<FaultRule[]>("/controls/faults"),
    addFault: (system: string, fault: FaultMode) =>
      post<FaultRule>("/controls/faults", { system, fault }),
    clearFaults: () => request<void>("/controls/faults", { method: "DELETE" }),
    auditEvents: (filters) => {
      const query = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== "") query.set(key, String(value));
      });
      const suffix = query.toString();
      return request<AuditEvent[]>(`/audit${suffix ? `?${suffix}` : ""}`);
    },
    auditEvent: (id) => request<AuditEventDetail>(`/audit/${encodeURIComponent(id)}`),
    verifyAudit: () => request<VerifyResult>("/audit/verify"),
    definitions: () => request<Definition[]>("/definitions"),
    employees: () => request<EmployeeSummary[]>("/employees"),
    employee: (id) => request<EmployeeRecord>(`/employees/${encodeURIComponent(id)}`),
    team: () => request("/team"),
    inviteMember: (person) => post("/team", person),
    memberLink: (email) => post("/team/links", { email }),
    removeMember: (email) => post<void>("/team/removals", { email }),
    join: (token) => post("/auth/join", { token }),
    joinerLink: (ref) => post(`/hires/${encodeURIComponent(ref)}/sign-in-link`),
    myOnboarding: () => request("/me/onboarding"),
    myOnboardingLink: () => post("/me/onboarding/link"),
    employeeDocuments: (id) => request<DocumentCheck[]>(`/employees/${encodeURIComponent(id)}/documents`),
    runDocuments: (id) => request<DocumentCheck[]>(`/runs/${encodeURIComponent(id)}/documents`),
    openDocument: async (id) => (await send(`/documents/${encodeURIComponent(id)}/file`)).blob(),
    acknowledgePolicies: async (token, policies) => {
      await post("/policies/acknowledgements", { token, policies });
    },
    checkImport: (files, choices, agreed) => upload<ImportCheck>("/imports/check", files, choices, agreed),
    runImport: (files, choices, agreed, fingerprint) =>
      upload<ImportResult>("/imports", files, choices, agreed, fingerprint),
    hires: () => request<Hire[]>("/hires"),
    hireManagers: () => request<HireManager[]>("/hires/managers"),
    createHire: (hire) => post<Hire>("/hires", hire),
    startOnboarding: (ref) => post<{ run_id: string }>(`/hires/${encodeURIComponent(ref)}/onboarding`),
    startExit: (resignation) =>
      post<{ run_ids: string[] }>("/events", {
        event: "employment.resignation.submitted",
        subject_id: resignation.employee_code,
        payload: resignation,
      }),
    chatApps: () => request<ChatApp[]>("/chat-apps"),
    createChatLinkCode: (app) => post<ChatLinkCode>(`/chat-apps/${app}/code`),
    disconnectChatApp: (app) => request<void>(`/chat-apps/${app}`, { method: "DELETE" }),
    dataRequests: () => request<DataRequest[]>("/data-requests"),
    raiseDataRequest: (type, details) =>
      post<{ id: string; run_id: string | null }>("/data-requests", { type, details: details || null }),
    chat: (text, confidential) => post<ChatReply>("/chat", { text, confidential: confidential ?? false }),
    uploadDocuments: async (token, files, consents) => {
      // Multipart, so the browser sets the header. The signed link is the credential, not a session.
      const form = new FormData();
      form.append("token", token);
      files.forEach(({ category, file }) => {
        form.append("categories", category);
        form.append("files", file);
      });
      consents.forEach((purpose) => form.append("consents", purpose));
      let response: Response;
      try {
        response = await fetch(`${baseUrl}/api/v1/documents`, { method: "POST", body: form });
      } catch {
        throw new ApiError("We could not reach the server. Please try again.", 0);
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
        const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
        throw new ApiError(detail, response.status);
      }
      return (await response.json()) as UploadResult;
    },
  };
}

const baseUrl = process.env.NEXT_PUBLIC_RELAY_API_URL;

export const api: RelayApi = baseUrl ? createHttpApi(baseUrl.replace(/\/$/, "")) : createFixtureApi(() => storedSession()?.user.roles ?? []);

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
