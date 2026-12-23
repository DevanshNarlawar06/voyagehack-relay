"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { StepOwner } from "@/components/agent";
import { RunTable } from "@/components/run-table";
import { Avatar, Card, EmptyState, ErrorState, LoadingState, PageHeader, buttonVariants } from "@/components/ui";
import { DueBadge, HolderBadge, TaskFacts } from "@/components/work";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, humanize, percent, roleLabel, slaLabel, splitSubject } from "@/lib/format";
import { isOpen } from "@/lib/hiring";
import type { Applicant, HumanTask, RunSummary } from "@/lib/types";
import { useApplicants } from "@/lib/use-applicants";
import { useNow } from "@/lib/use-now";
import { useTasks } from "@/lib/use-tasks";
import { holderOf, type HolderKind } from "@/lib/work";

const CAN_HIRE = ["hr_admin", "hr_ops"];
const SHOWN = 6;
const NUMBER_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];
const inWords = (count: number) => NUMBER_WORDS[count] ?? String(count);

// What needs a look first.
const URGENCY: Record<HolderKind, number> = {
  you: 0, failed: 1, paused: 2, person: 3, waiting: 4, relay: 5, done: 6, cancelled: 7,
};

const isForbidden = (error: unknown) => error instanceof ApiError && error.status === 403;

function KeyNumbers({ runs, applicants }: { runs?: RunSummary[]; applicants?: Applicant[] }) {
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: () => api.metrics(), retry: false, refetchInterval: 30_000 });
  const underWay = (...names: string[]) =>
    runs?.filter((run) => names.includes(run.definition_name) && run.status !== "completed" && run.status !== "cancelled").length;
  const at = (stage: Applicant["stage"]) => applicants?.filter((person) => person.stage === stage).length;
  const tiles: [string, string | number | undefined, string][] = [
    ["Being considered", applicants?.filter((person) => isOpen(person.stage)).length, "/hiring"],
    ["Ready to shortlist", at("shortlist"), "/hiring"],
    ["Interviewing", at("interview"), "/hiring"],
    ["Joining", underWay("onboarding"), "/runs?workflow=onboarding"],
    ["Leaving", underWay("exit"), "/runs?workflow=exit"],
    [
      "Steps done by agents",
      metrics.data && metrics.data.completed_runs > 0 ? percent(metrics.data.step_automation_rate) : undefined,
      "/insights",
    ],
  ];
  // A tile is left out when the reader's role may not see its number.
  const shown = tiles.filter(([, value]) => value !== undefined);
  if (shown.length === 0) return null;
  return (
    <ul aria-label="Key numbers" className="grid grid-cols-2 border-y border-foreground sm:grid-cols-3 lg:auto-cols-fr lg:grid-flow-col lg:grid-cols-none">
      {shown.map(([label, value, href]) => (
        <li key={label}>
          <Link href={href} className="block h-full px-1 py-4 hover:bg-muted lg:px-3">
            <span className="block font-serif text-[40px] leading-none">{value}</span>
            <span className="mt-2 block text-sm text-muted-foreground">{label}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

interface Subject {
  name?: string;
  detail?: string;
  href: string;
}

/** The decisions waiting for the reader, most urgent first and in full. */
function NeedsYou({ tasks, subjectOf, now }: { tasks: HumanTask[]; subjectOf: (task: HumanTask) => Subject; now: number }) {
  const [first, ...rest] = tasks;
  const subject = subjectOf(first);
  const sla = slaLabel(first.sla_due_at, now);
  const isHiring = first.action.startsWith("hiring.");
  return (
    <section aria-labelledby="needs-you">
      <h2 id="needs-you" className="mb-2.5 font-semibold">Needs you</h2>
      <Card className="overflow-hidden">
        <div className="space-y-4 p-5">
          <div>
            <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
              <h3 className="text-xl leading-snug font-semibold">{first.title}</h3>
              {first.sla_due_at && (
                <span
                  className={cn(
                    "rounded-full px-2.5 py-0.5 text-[13px] font-semibold",
                    sla.overdue ? "bg-danger text-danger-foreground" : "bg-turn text-turn-foreground",
                  )}
                >
                  {sla.text}
                </span>
              )}
            </div>
            {subject.name && (
              <p className="mt-0.5 text-sm text-muted-foreground">{[subject.name, subject.detail].filter(Boolean).join(", ")}</p>
            )}
            {!isHiring && <p className="mt-2 text-[15px]">{first.context_packet.summary}</p>}
          </div>
          {!isHiring && <TaskFacts facts={first.context_packet.facts} compareOnly />}
          <Link href={subject.href} className={cn(buttonVariants({ variant: "primary" }), "max-sm:w-full")}>
            Review and decide
          </Link>
        </div>
        {rest.length > 0 && (
          <ul className="border-t border-border">
            {rest.slice(0, SHOWN - 1).map((task) => {
              const { name, detail, href } = subjectOf(task);
              return (
                <li key={task.id} className="border-b border-border last:border-b-0">
                  <Link href={href} className="flex items-center gap-3 px-5 py-3 hover:bg-muted">
                    <Avatar name={name ?? task.title} turn />
                    <span className="min-w-0 flex-1 leading-snug">
                      <span className="block font-semibold">{name ?? task.title}</span>
                      <span className="block text-[13px] text-muted-foreground">{name ? [task.title, detail].filter(Boolean).join(". ") : detail}</span>
                    </span>
                    {task.sla_due_at && <DueBadge due={task.sla_due_at} now={now} mine />}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
      {rest.length >= SHOWN && (
        <Link href="/inbox" className="mt-3 inline-block text-sm font-semibold underline underline-offset-4">
          See all {tasks.length} in your inbox
        </Link>
      )}
    </section>
  );
}

function AgentsNow() {
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api.agents(), retry: false, staleTime: Infinity });
  const activity = useQuery({
    queryKey: ["agent-activity"],
    queryFn: () => api.agentActivity(),
    retry: false,
    refetchInterval: ({ state }) => (state.status === "error" ? false : 10_000),
  });
  if (!agents.data || !activity.data) return null;
  return (
    <section aria-labelledby="agents-now">
      <div className="mb-2.5 flex items-baseline justify-between">
        <h2 id="agents-now" className="font-semibold">What your agents are doing</h2>
        <Link href="/agents" className="text-sm font-semibold underline underline-offset-4">Meet them</Link>
      </div>
      <Card>
        <ul className="divide-y divide-border">
          {activity.data.map((row) => (
            <li key={row.agent} className="flex items-center gap-3 px-5 py-3">
              <StepOwner agent={row.agent} busy={row.working > 0} />
              <span className="min-w-0 flex-1 leading-snug">
                <span className="block font-semibold">{agents.data.find((agent) => agent.id === row.agent)?.name}</span>
                <span className="block text-[13px] text-muted-foreground">
                  {row.last ? `Last: ${row.last}` : "Nothing yet this week"}
                </span>
              </span>
              <span className="text-right text-sm leading-snug">
                <span className="block">{row.working > 0 ? `${row.working} in progress` : "Free"}</span>
                <span className="block text-[13px] text-muted-foreground">{row.done} done this week</span>
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </section>
  );
}

function WaitingOnOthers({ tasks, waiting, applicants, roles, subjectOf, now }: {
  tasks: HumanTask[];
  waiting: RunSummary[];
  applicants?: Applicant[];
  roles: string[];
  subjectOf: (task: HumanTask) => Subject;
  now: number;
}) {
  const row = "flex items-center gap-3 border-t border-border py-3 first:border-t-0";
  return (
    <Card className="px-5 pt-4 pb-2">
      <h2 className="pb-1 font-semibold">{waiting.length > 0 ? "Waiting elsewhere" : "Waiting on other people"}</h2>
      <ul>
        {tasks.slice(0, SHOWN).map((task) => {
          const { name } = subjectOf(task);
          return (
            <li key={task.id} className={row}>
              <Avatar name={name ?? task.title} />
              <div className="min-w-0 flex-1 text-sm leading-snug">
                <p className="font-semibold">{name ?? task.title}</p>
                <p className="text-[13px] text-muted-foreground">
                  {name ? `${task.title}, with ${roleLabel(task.assignee_role)}` : `With ${roleLabel(task.assignee_role)}`}
                </p>
              </div>
              <DueBadge due={task.sla_due_at} now={now} />
            </li>
          );
        })}
        {waiting.slice(0, Math.max(0, SHOWN - tasks.length)).map((run) => {
          const { name } = splitSubject(run.subject_label);
          const applicant = applicants?.find((person) => person.run_id === run.id);
          return (
            <li key={run.id} className={row}>
              <Avatar name={name} />
              <div className="min-w-0 flex-1 text-sm leading-snug">
                <Link href={applicant ? `/hiring/${applicant.ref}` : `/runs/${run.id}`} className="font-semibold hover:underline">{name}</Link>
                <p className="text-[13px] text-muted-foreground">{humanize(run.definition_name)}</p>
              </div>
              <HolderBadge holder={holderOf(run, [], roles)} />
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

export default function HomePage() {
  const { hasRole } = useAuth();
  const now = useNow();
  const { query: tasks, all, mine, others, roles } = useTasks();
  const { applicants, applicantOf } = useApplicants();
  const runs = useQuery({ queryKey: ["runs", undefined, undefined], queryFn: () => api.runs(), refetchInterval: 5_000 });

  if (tasks.isPending || runs.isPending) {
    return (
      <>
        <PageHeader title="Home" />
        <LoadingState label="Loading your work" rows={5} />
      </>
    );
  }

  const list = runs.data ?? [];
  const active = list
    .filter((run) => run.status !== "completed" && run.status !== "cancelled")
    .sort((a, b) => URGENCY[holderOf(a, all, roles).kind] - URGENCY[holderOf(b, all, roles).kind]);
  // The API lists only the reader's own tasks, so other waits come from the runs.
  // Those may be for a person or a date, so the page does not claim to know which.
  const waiting = active.filter((run) => holderOf(run, all, roles).kind === "waiting");
  const elsewhere = others.length + waiting.length;
  // Not every role may read tasks or runs. That is a smaller page, not a broken one.
  const failure = [tasks, runs].find((query) => query.isError && !isForbidden(query.error));

  const subjectOf = (task: HumanTask): Subject => {
    const applicant = applicantOf(task);
    if (applicant) return { name: applicant.name, detail: applicant.job_title, href: `/hiring/${applicant.ref}` };
    const run = list.find((candidate) => candidate.id === task.run_id);
    const subject = run && splitSubject(run.subject_label);
    return { name: subject?.name, detail: subject?.role ?? undefined, href: `/inbox?task=${task.id}` };
  };

  const title = tasks.isError
    ? "Work under way"
    : mine.length === 0
      ? "Nothing needs you right now"
      : `${inWords(mine.length)} ${mine.length === 1 ? "decision needs" : "decisions need"} you`;
  const description =
    elsewhere > 0
      ? `${inWords(elsewhere)} ${mine.length > 0 ? "more " : ""}${elsewhere === 1 ? "is" : "are"} waiting ${waiting.length > 0 ? "elsewhere" : "on other people"}.`
      : active.length > 0
        ? "Relay is handling the rest."
        : undefined;

  return (
    <>
      <PageHeader
        title={title}
        description={description}
        actions={
          hasRole(...CAN_HIRE) && (
            <Link href="/hires?add=1" className={buttonVariants({ variant: mine.length > 0 ? "secondary" : "primary" })}>
              Add a new hire
            </Link>
          )
        }
      />
      <div className="space-y-9">
        <KeyNumbers runs={runs.data} applicants={applicants} />
        <div className="grid items-start gap-x-8 gap-y-9 lg:grid-cols-2">
          {mine.length > 0 && <NeedsYou tasks={mine} subjectOf={subjectOf} now={now} />}
          <AgentsNow />
        </div>
        {failure && <ErrorState error={failure.error} onRetry={() => failure.refetch()} />}
        {elsewhere > 0 && (
          <WaitingOnOthers tasks={others} waiting={waiting} applicants={applicants} roles={roles} subjectOf={subjectOf} now={now} />
        )}
        {runs.data && (
          <section aria-labelledby="under-way">
            <div className="mb-2.5 flex items-baseline justify-between px-1">
              <h2 id="under-way" className="font-semibold">Under way</h2>
              <Link href="/runs" className="text-sm font-semibold text-accent hover:underline">All runs</Link>
            </div>
            {active.length > 0 ? (
              <RunTable runs={active.slice(0, SHOWN)} tasks={all} roles={roles} caption="Runs under way" />
            ) : (
              <EmptyState title="No runs under way" description="A run starts when a new hire's offer is approved and onboarding begins." />
            )}
          </section>
        )}
      </div>
    </>
  );
}
