// The hiring, workflow and company half of the demo data. The JSON files are saved responses of the
// real API running the synthetic seed, loaded only when a page asks for them.
import type {
  Applicant,
  ApplicantPage,
  Company,
  HiringDecision,
  HumanTask,
  Job,
  RelayApi,
  WorkflowChanges,
  WorkflowCheck,
  WorkflowDetail,
} from "@/lib/types";
import { changeCount, describeAdded, stillUsing, withChanges, withoutRemoved } from "@/lib/workflow-draft";

interface HiringData {
  jobs: Job[];
  managers: { id: string; name: string }[];
  applicants: ApplicantPage[];
}

const STAMP = /^\d{4}-\d\d-\d\dT/;

/** Move every timestamp so that the newest one is a few minutes ago. */
function recent<T>(data: T): T {
  let newest = 0;
  const visit = (value: unknown, change: (stamp: string) => string): unknown => {
    if (typeof value === "string") return STAMP.test(value) ? change(value) : value;
    if (Array.isArray(value)) return value.map((item) => visit(item, change));
    if (value && typeof value === "object") {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, visit(item, change)]));
    }
    return value;
  };
  visit(data, (stamp) => {
    newest = Math.max(newest, Date.parse(stamp));
    return stamp;
  });
  const shift = Date.now() - 5 * 60_000 - newest;
  return visit(data, (stamp) => new Date(Date.parse(stamp) + shift).toISOString()) as T;
}

function once<T>(load: () => Promise<T>): () => Promise<T> {
  let kept: Promise<T> | undefined;
  return () => (kept ??= load());
}

const hiring = once(async () => recent((await import("./hiring.json")).default as unknown as HiringData));
const workflows = once(async () => recent((await import("./workflows.json")).default as unknown as WorkflowDetail[]));
const team = once(async () => recent((await import("./agents.json")).default as unknown as {
  agents: Awaited<ReturnType<RelayApi["agents"]>>;
  activity: Awaited<ReturnType<RelayApi["agentActivity"]>>;
}));
const book = once(async () => (await import("./company.json")).default as unknown as Company);

const copy = <T,>(value: T): T => structuredClone(value);

// The same titles and options as the API gives.
const TASKS = {
  shortlist: { step: "shortlist", action: "hiring.candidate.shortlist_decision", title: "Decide whether to meet this applicant", role: "hr_ops", options: ["shortlist", "reject"] },
  interview: { step: "interview_notes", action: "hiring.interview.record", title: "Add your interview notes", role: "manager", options: ["send_notes"] },
  final_choice: { step: "final_choice", action: "hiring.final_decision", title: "Make the final choice", role: "manager", options: ["choose", "reject"] },
} as const;

const kindOf = (person: ApplicantPage) => TASKS[person.stage as keyof typeof TASKS];
const taskIdOf = (person: ApplicantPage) => (kindOf(person) ? `${person.ref}-${person.stage}` : null);

function taskFor(person: ApplicantPage): HumanTask | null {
  const kind = kindOf(person);
  const id = taskIdOf(person);
  if (!kind || !id) return null;
  const facts: Record<string, string> = { "Application name": person.name, "Application job title": person.job_title };
  if (person.stage !== "interview" && person.score !== null) facts["Result score"] = String(person.score);
  return {
    id,
    run_id: person.run_id,
    step_id: kind.step,
    kind: "reserved_decision",
    action: kind.action,
    title: kind.title,
    assignee_role: kind.role,
    status: "open",
    options: [...kind.options],
    sla_due_at: null,
    context_packet: { summary: `${person.name} applied for ${person.job_title}.`, facts },
    decision: null,
    reason: null,
  };
}

/** What the signed-in person may see: a manager gets no score or HR reason before sending notes. */
function seenBy(person: ApplicantPage, roles: string[]): ApplicantPage {
  const page = structuredClone(person);
  const kind = kindOf(person);
  page.open_task_id = kind && roles.includes(kind.role) ? taskIdOf(person) : null;
  if (roles.includes("hr_admin") || roles.includes("hr_ops")) return page;
  if (["reading", "shortlist", "interview"].includes(person.stage)) {
    Object.assign(page, { score: null, not_shown: [], proof: [], score_hidden: true });
    page.decisions = page.decisions.map((decision) => ({ ...decision, reason: null }));
  }
  return page;
}

/** Hiring decisions waiting for someone, as inbox tasks. */
export async function demoHiringTasks(): Promise<HumanTask[]> {
  return (await hiring()).applicants.map(taskFor).filter((task) => task !== null);
}

/** Record a hiring decision, or return null if the task is not one. */
export async function decideDemoHiring(
  id: string,
  option: string,
  reason: string,
  output: Record<string, string | boolean> = {},
): Promise<HumanTask | null> {
  const person = (await hiring()).applicants.find((row) => taskIdOf(row) === id);
  const task = person && taskFor(person);
  if (!person || !task) return null;
  if (option === "reject" && !reason.trim()) throw new Error("Please give a reason for this decision.");
  const decision: HiringDecision = {
    title: person.steps.find((step) => step.id === task.step_id)?.title ?? task.title,
    by: task.assignee_role === "manager" ? "Arjun Rao" : "Meera Nair",
    option: String(output.recommendation ?? option),
    reason: reason.trim() || null,
    notes: output.notes ? String(output.notes) : null,
    at: new Date().toISOString(),
  };
  person.decisions.push(decision);
  const done = (ids: string[]) =>
    person.steps.forEach((step) => {
      if (ids.includes(step.id)) Object.assign(step, { status: "SUCCEEDED", finished_at: decision.at });
    });
  const start = (step: string) => {
    const row = person.steps.find((candidate) => candidate.id === step);
    if (row) row.status = "WAITING_HUMAN";
  };
  if (option === "reject") {
    person.stage = "declined";
    done([task.step_id ?? "", "write_decline", "send_decline", "close_declined"]);
    person.steps.forEach((step) => {
      if (step.status === "PENDING" || step.status === "WAITING_HUMAN") step.status = "SKIPPED";
    });
  } else if (option === "shortlist") {
    person.stage = "interview";
    person.interview = "Two working days from now, 11:00 am";
    done(["shortlist", "plan_interview", "book_interview", "write_invite", "send_invite"]);
    start("interview_notes");
  } else if (option === "send_notes") {
    person.stage = "final_choice";
    done(["interview_notes"]);
    start("final_choice");
  } else {
    person.stage = "offer";
    done(["final_choice"]);
  }
  return { ...task, status: "decided", decision: option, reason };
}

const inList = ({ ref, name, job_ref, job_title, applied_at, stage, score, not_shown, run_id }: ApplicantPage): Applicant => ({
  ref, name, job_ref, job_title, applied_at, stage, score, not_shown, run_id,
});

function check(flow: WorkflowDetail): WorkflowCheck {
  const summary = flow.draft?.summary ?? [];
  const problems = flow.draft?.problems ?? [];
  return { ready: summary.length > 0 && problems.length === 0, summary, problems };
}

/** Why some steps cannot be taken out, as the API says it. */
function problemsOf(flow: WorkflowDetail, changes: WorkflowChanges): string[] {
  const steps = withChanges(flow.step_list, changes, null);
  return steps
    .filter((step) => step.isRemoved)
    .flatMap((step) =>
      step.locked_because
        ? [`“${step.title}” cannot be taken out. ${step.locked_because}`]
        : stillUsing(steps, step).map((user) => `“${step.title}” cannot be taken out while “${user.title}” uses what it passes on.`),
    );
}

function summarize(flow: WorkflowDetail, changes: WorkflowChanges): string[] {
  const title = (id: string) => flow.step_list.find((step) => step.id === id)?.title ?? "another new step";
  const times = (hours: number[], tell: number | null | undefined) =>
    [hours.length ? `remind after ${hours.join(", ")} hours` : "no reminders", tell && `tell someone after ${tell} hours`]
      .filter(Boolean)
      .join(", ");
  return [
    ...withChanges(flow.step_list, { ...changes, added: [], removed: [] }, null)
      .filter((step) => changes.settings[step.id])
      .map((step) => `${step.title}: ${times(step.remind_after_hours, step.escalate_after_hours)}`),
    ...changes.added.map((step) => `New step after “${title(step.after)}”: ${describeAdded(step, flow.message_to)}`),
    ...changes.removed.map((id) => `Taken out: ${title(id)}`),
  ];
}

type DemoPart = Pick<
  RelayApi,
  | "agents" | "agentActivity" | "workflows" | "workflow" | "saveWorkflowDraft" | "discardWorkflowDraft"
  | "checkWorkflow" | "activateWorkflow" | "rollbackWorkflow" | "jobs" | "jobManagers" | "createJob"
  | "applicants" | "applicant" | "addApplicant" | "company"
>;

export function createDemoPart(roles: () => string[]): DemoPart {
  // Hiring is for HR and hiring managers, as in the API.
  const people = async () => {
    const mine = roles();
    if (!mine.some((role) => ["hr_admin", "hr_ops", "manager"].includes(role))) throw new Error("Your role cannot see hiring.");
    return (await hiring()).applicants;
  };
  const find = async (name: string) => {
    const flow = (await workflows()).find((row) => row.name === name);
    if (!flow) throw new Error("This workflow was not found.");
    return flow;
  };
  // Steps of every version made live here, so going back works.
  const kept = new Map<string, WorkflowDetail["step_list"]>();
  const makeLive = (flow: WorkflowDetail, version: number, label: string, steps: WorkflowDetail["step_list"]) => {
    kept.set(`${flow.name}@${flow.version}`, flow.step_list);
    flow.step_list = steps;
    flow.version = version;
    flow.version_label = label;
    flow.steps = steps.length;
    flow.draft = null;
    flow.has_draft = false;
    flow.versions = [
      ...(flow.versions.some((row) => row.version === version)
        ? []
        : [{ version, label, live: true, activated_by: null, activated_at: null }]),
      ...flow.versions,
    ].map((row) =>
      row.version === version
        ? { ...row, live: true, activated_by: "Meera Nair", activated_at: new Date().toISOString() }
        : { ...row, live: false },
    );
    return copy(flow.versions.find((row) => row.live)!);
  };
  return {
    agents: async () => copy((await team()).agents),
    agentActivity: async () => copy((await team()).activity),
    workflows: async () =>
      (await workflows()).map(({ name, label, description, version, version_label, editable, why_locked, has_draft, steps, people_steps }) => ({
        name, label, description, version, version_label, editable, why_locked, has_draft, steps, people_steps,
      })),
    workflow: async (name) => copy(await find(name)),
    saveWorkflowDraft: async (name, changes) => {
      const flow = await find(name);
      flow.draft = changeCount(changes)
        ? { changes: copy(changes), base_version: flow.version, updated_by: "Meera Nair", summary: summarize(flow, changes), problems: problemsOf(flow, changes) }
        : null;
      flow.has_draft = Boolean(flow.draft);
      return check(flow);
    },
    discardWorkflowDraft: async (name) => {
      const flow = await find(name);
      flow.draft = null;
      flow.has_draft = false;
    },
    checkWorkflow: async (name) => check(await find(name)),
    activateWorkflow: async (name) => {
      const flow = await find(name);
      if (!flow.draft) throw new Error("There is nothing to make live.");
      if (flow.draft.problems.length) throw new Error(flow.draft.problems.join(" "));
      const next = Math.max(1000, ...flow.versions.map((row) => row.version)) + 1;
      const steps = withoutRemoved(withChanges(flow.step_list, flow.draft.changes, flow.message_to));
      return makeLive(flow, next, `Your version ${next - 1000}`, steps);
    },
    rollbackWorkflow: async (name, version) => {
      const flow = await find(name);
      const steps = kept.get(`${name}@${version}`);
      const row = flow.versions.find((candidate) => candidate.version === version);
      if (!row || !steps) throw new Error("The demo data only holds versions from this visit.");
      return makeLive(flow, version, row.label, steps);
    },
    jobs: async () => {
      const applicants = await people();
      const { jobs } = await hiring();
      return copy(jobs).map((job) => {
        const those = applicants.filter((row) => row.job_ref === job.ref);
        const stages: Job["stages"] = {};
        those.forEach((row) => (stages[row.stage] = (stages[row.stage] ?? 0) + 1));
        return { ...job, applicants: those.length, stages };
      });
    },
    jobManagers: async () => copy((await hiring()).managers),
    createJob: async (body) => {
      const data = await hiring();
      const job: Job = {
        ...body,
        ref: `JOB-${data.jobs.length + 1}`,
        manager_name: data.managers.find((row) => row.id === body.manager_user_id)?.name ?? "",
        open: true,
        requirements: body.requirements.map((row, index) => ({ ...row, id: `r${index + 1}` })),
        applicants: 0,
        stages: {},
      };
      data.jobs.unshift(job);
      return copy(job);
    },
    applicants: async (jobRef, search = "") => {
      const words = search.toLowerCase().split(/\s+/).filter(Boolean);
      return (await people())
        .filter((row) => !jobRef || row.job_ref === jobRef)
        .filter((row) => {
          const text = `${row.name} ${row.job_title} ${row.resume}`.toLowerCase();
          return words.every((word) => text.includes(word));
        })
        .map((row) => inList(seenBy(row, roles())));
    },
    applicant: async (ref) => {
      const row = (await people()).find((candidate) => candidate.ref === ref);
      if (!row) throw new Error("This was not found.");
      return seenBy(row, roles());
    },
    addApplicant: async (jobRef, body) => {
      const data = await hiring();
      const job = data.jobs.find((row) => row.ref === jobRef);
      if (!job) throw new Error("This was not found.");
      const steps = copy(data.applicants[0].steps).map((step) => ({ ...step, status: "PENDING" as const, finished_at: null }));
      const page: ApplicantPage = {
        ref: `APP-${data.applicants.length + 1}`,
        name: body.full_name,
        job_ref: job.ref,
        job_title: job.title,
        applied_at: new Date().toISOString(),
        stage: "reading",
        score: null,
        not_shown: [],
        run_id: null,
        email: body.email,
        manager_name: job.manager_name,
        resume: body.resume_text ?? null,
        resume_seen: body.resume_text ?? null,
        score_hidden: false,
        proof: [],
        interview: null,
        steps,
        decisions: [],
        open_task_id: null,
        hire_ref: null,
      };
      data.applicants.unshift(page);
      return copy(inList(page));
    },
    company: async () => copy(await book()),
  };
}
