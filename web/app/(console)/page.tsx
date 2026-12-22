"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { RunTable } from "@/components/run-table";
import { Avatar, Card, EmptyState, ErrorState, LoadingState, PageHeader, buttonVariants } from "@/components/ui";
import { DueBadge, HolderBadge, TaskFacts } from "@/components/work";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, duration, humanize, inr, percent, roleLabel, slaLabel, splitSubject } from "@/lib/format";
import type { HumanTask, RunSummary } from "@/lib/types";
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

/** The most urgent decision, with enough context to know what it is about. */
function NextDecision({ task, run, more, now }: { task: HumanTask; run?: RunSummary; more: number; now: number }) {
  const subject = run && splitSubject(run.subject_label);
  const sla = slaLabel(task.sla_due_at, now);
  return (
    <Card className="overflow-hidden">
      <div
        className={cn(
          "flex justify-between gap-3 px-5 py-2 text-[13px] font-semibold",
          sla.overdue ? "bg-danger text-danger-foreground" : "bg-turn text-turn-foreground",
        )}
      >
        <span>Your turn</span>
        <span>{sla.text}</span>
      </div>
      <div className="space-y-4 p-5">
        <div>
          <h2 className="text-xl leading-snug font-semibold">{task.title}</h2>
          {subject && (
            <p className="mt-0.5 text-sm text-muted-foreground">{[subject.name, subject.role].filter(Boolean).join(", ")}</p>
          )}
          <p className="mt-2 text-sm">{task.context_packet.summary}</p>
        </div>
        <TaskFacts facts={task.context_packet.facts} compareOnly />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Link href={`/inbox?task=${task.id}`} className={cn(buttonVariants({ variant: "primary" }), "max-sm:w-full")}>
            Review and decide
          </Link>
          {more > 0 && (
            <Link href="/inbox" className="py-2 text-sm font-semibold text-accent hover:underline">
              {more} more for you
            </Link>
          )}
        </div>
      </div>
    </Card>
  );
}

function WaitingOnOthers({ tasks, runs, waiting, roles, now }: {
  tasks: HumanTask[];
  runs: RunSummary[];
  waiting: RunSummary[];
  roles: string[];
  now: number;
}) {
  const row = "flex items-center gap-3 border-t border-border py-3 first:border-t-0";
  return (
    <Card className="px-5 pt-4 pb-2">
      <h2 className="pb-1 font-semibold">{waiting.length > 0 ? "Waiting elsewhere" : "Waiting on other people"}</h2>
      <ul>
        {tasks.slice(0, SHOWN).map((task) => {
          const run = runs.find((candidate) => candidate.id === task.run_id);
          const name = run ? splitSubject(run.subject_label).name : task.title;
          return (
            <li key={task.id} className={row}>
              <Avatar name={name} />
              <div className="min-w-0 flex-1 text-sm leading-snug">
                <p className="font-semibold">{name}</p>
                <p className="text-[13px] text-muted-foreground">
                  {run ? `${task.title}, with ${roleLabel(task.assignee_role)}` : `With ${roleLabel(task.assignee_role)}`}
                </p>
              </div>
              <DueBadge due={task.sla_due_at} now={now} />
            </li>
          );
        })}
        {waiting.slice(0, Math.max(0, SHOWN - tasks.length)).map((run) => {
          const { name } = splitSubject(run.subject_label);
          return (
            <li key={run.id} className={row}>
              <Avatar name={name} />
              <div className="min-w-0 flex-1 text-sm leading-snug">
                <Link href={`/runs/${run.id}`} className="font-semibold hover:underline">{name}</Link>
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

function Numbers() {
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: () => api.metrics(), retry: false, refetchInterval: 30_000 });
  if (!metrics.data || metrics.data.completed_runs === 0) return null;
  const data = metrics.data;
  return (
    <section aria-label="Results so far" className="flex flex-wrap items-baseline gap-x-8 gap-y-3 px-1 pt-2">
      {[
        [percent(data.step_automation_rate), "steps automated"],
        [duration(data.cycle_time_p50_seconds), "typical run"],
        [inr(data.cost_per_workflow_inr), "cost per run"],
        [String(data.completed_runs), "runs completed"],
      ].map(([value, label]) => (
        <p key={label} className="flex items-baseline gap-2">
          <span className="text-xl font-bold">{value}</span>
          <span className="text-[13px] text-muted-foreground">{label}</span>
        </p>
      ))}
      <Link href="/insights" className="ml-auto text-sm font-semibold text-accent hover:underline max-sm:ml-0">
        See insights
      </Link>
    </section>
  );
}

export default function HomePage() {
  const { hasRole } = useAuth();
  const now = useNow();
  const { query: tasks, all, mine, others, roles } = useTasks();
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
      <div className="space-y-5">
        {failure && <ErrorState error={failure.error} onRetry={() => failure.refetch()} />}
        {(mine.length > 0 || elsewhere > 0) && (
          <div className={cn("grid items-start gap-5", mine.length > 0 && elsewhere > 0 && "lg:grid-cols-[3fr_2fr]")}>
            {mine.length > 0 && (
              <NextDecision task={mine[0]} run={list.find((run) => run.id === mine[0].run_id)} more={mine.length - 1} now={now} />
            )}
            {elsewhere > 0 && <WaitingOnOthers tasks={others} runs={list} waiting={waiting} roles={roles} now={now} />}
          </div>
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
        <Numbers />
      </div>
    </>
  );
}
