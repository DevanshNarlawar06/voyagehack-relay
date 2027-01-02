"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState } from "react";

import { RunDocuments } from "@/components/document-checks";
import { RunEvaluation } from "@/components/run-evaluation";
import { RunStages } from "@/components/run-stages";
import { RunStatusBadge, StepStatusBadge, stepLabel } from "@/components/status";
import { Avatar, Badge, Button, Card, ErrorState, LoadingState, buttonVariants, type Tone } from "@/components/ui";
import { DueBadge, HolderBadge, ProgressTrack } from "@/components/work";
import { api } from "@/lib/api";
import { cn, dateTime, humanize, inr, roleLabel, splitSubject } from "@/lib/format";
import type { HumanTask, RunLink, Step, StepStatus, TimelineEvent } from "@/lib/types";
import { useNow } from "@/lib/use-now";
import { useTasks } from "@/lib/use-tasks";
import { holderOf } from "@/lib/work";

// The step to open first: what is stuck, then what is waiting, then what is running.
const ATTENTION: StepStatus[] = ["FAILED", "PARKED", "WAITING_HUMAN", "RETRY_SCHEDULED", "PAUSED", "WAITING_TIMER", "RUNNING"];

const EFFECTS: Record<string, { label: string; tone: Tone }> = {
  ALLOW: { label: "Allowed", tone: "good" },
  REQUIRE_HUMAN: { label: "Needs a person", tone: "turn" },
  DENY: { label: "Refused", tone: "bad" },
};

function Field({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <dt className="text-[13px] text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm break-words">{value ?? "—"}</dd>
    </div>
  );
}

/** Says in one line why the run is where it is, and who can move it on. */
function Situation({ step, task, mine, now }: { step: Step; task?: HumanTask; mine: boolean; now: number }) {
  const name = humanize(step.step_id);
  const stuck = step.status === "FAILED" || step.status === "PARKED";
  const title = stuck
    ? `${name} did not finish`
    : step.status === "WAITING_HUMAN"
      ? (task?.title ?? `${name} needs a person`)
      : step.status === "RUNNING"
        ? `Relay is on it: ${name.toLowerCase()}`
        : `${name}: ${stepLabel(step.status).toLowerCase()}`;
  const why = step.error ?? (step.status === "WAITING_HUMAN" ? (task?.context_packet.summary ?? step.decision?.reason) : null);
  return (
    <Card className={cn("flex flex-wrap items-center gap-x-8 gap-y-4 p-5", stuck && "border-danger/40")}>
      <div className="min-w-0 flex-[2_1_20rem]">
        <h2 className="text-lg leading-snug font-semibold">{title}</h2>
        {why && <p className={cn("mt-1 text-sm", stuck ? "text-danger" : "text-muted-foreground")}>{why}</p>}
      </div>
      {task && (
        <div className="flex flex-wrap items-center gap-3">
          <DueBadge due={task.sla_due_at} now={now} mine={mine} />
          {mine ? (
            <Link href={`/inbox?task=${task.id}`} className={buttonVariants({ variant: "primary" })}>
              Review and decide
            </Link>
          ) : (
            <span className="text-sm">With {roleLabel(task.assignee_role)}</span>
          )}
        </div>
      )}
    </Card>
  );
}

function StepPanel({ step }: { step: Step }) {
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">{humanize(step.step_id)}</h2>
        <StepStatusBadge status={step.status} />
        {step.human_touched && <Badge tone="turn">A person stepped in</Badge>}
      </div>
      {step.error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {step.error}
        </p>
      )}
      <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Policy check" value={step.decision ? (EFFECTS[step.decision.effect]?.label ?? step.decision.effect) : null} />
        <Field label="Why" value={step.decision?.reason ?? null} />
        <Field label="Rule" value={step.decision?.rule_ids.join(", ") ?? null} />
        <Field label="Finished" value={dateTime(step.finished_at)} />
      </dl>
      <details className="mt-4 border-t border-border pt-3">
        <summary className="text-sm font-semibold text-accent">Technical details</summary>
        <dl className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Kind" value={step.kind} />
          <Field label="Action" value={step.action} />
          <Field label="Attempts" value={String(step.attempt)} />
          <Field label="Started" value={dateTime(step.started_at)} />
          <Field label="Policy version" value={step.decision?.policy_version ?? null} />
          <Field label="Model" value={step.model_id} />
          <Field label="Prompt version" value={step.prompt_version} />
          <Field label="Cost" value={inr(step.cost_inr, 4)} />
        </dl>
      </details>
    </Card>
  );
}

function LinkedRun({ label, run }: { label: string; run: RunLink }) {
  return (
    <li className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-xs text-muted-foreground">{label}</span>
      <Link href={`/runs/${run.id}`} className="font-semibold text-accent hover:underline">
        {humanize(run.definition_name)}
      </Link>
      <span className="text-xs text-muted-foreground">{run.subject_label}</span>
      <RunStatusBadge status={run.status} />
    </li>
  );
}

function LinkedRuns({ parent, kids: started }: { parent?: RunLink | null; kids?: RunLink[] }) {
  const kids = started ?? [];
  if (!parent && kids.length === 0) return null;
  return (
    <Card className="p-5">
      <h2 className="font-semibold">Linked runs</h2>
      <ul className="mt-3 space-y-2">
        {parent && <LinkedRun label="Started by" run={parent} />}
        {kids.map((child) => (
          <LinkedRun key={child.id} label="Started" run={child} />
        ))}
      </ul>
    </Card>
  );
}

/** The run's record. Routine approvals are counted; anything else is always listed. */
function RunRecord({ events }: { events: TimelineEvent[] }) {
  const [all, setAll] = useState(false);
  const count = (effect: string) => events.filter((event) => event.effect === effect).length;
  const notable = events.filter((event) => event.effect && event.effect !== "ALLOW");
  const shown = all ? events : notable;
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h2 className="mr-1 font-semibold">Record</h2>
        {Object.entries(EFFECTS).map(
          ([effect, { label, tone }]) =>
            count(effect) > 0 && (
              <Badge key={effect} tone={tone}>
                {count(effect)} {label.toLowerCase()}
              </Badge>
            ),
        )}
        {events.length > 0 && (
          <Button size="sm" className="ml-auto" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? "Show less" : `Show all ${events.length} entries`}
          </Button>
        )}
      </div>
      {events.length === 0 && <p className="mt-2 text-sm text-muted-foreground">Nothing has happened on this run yet.</p>}
      {shown.length > 0 && (
        <ol className="mt-4 divide-y divide-border border-t border-border">
          {shown.map((event) => (
            <li key={event.seq} className="py-2.5 text-sm">
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                <span className="font-semibold">{humanize(event.step_id ?? event.action)}</span>
                {event.effect && (
                  <Badge tone={EFFECTS[event.effect]?.tone ?? "neutral"}>{EFFECTS[event.effect]?.label ?? event.effect}</Badge>
                )}
                <span className="text-[13px] text-muted-foreground sm:ml-auto">{dateTime(event.ts)}</span>
              </div>
              {event.effect !== "ALLOW" && event.reasoning && <p className="mt-0.5">{event.reasoning}</p>}
              <p className="mt-0.5 text-[13px] break-words text-muted-foreground">
                {event.action}, by {event.actor_id}
              </p>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [selected, setSelected] = useState<string | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const now = useNow();
  const { all: tasks, roles } = useTasks();
  const run = useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), refetchInterval: 2_000 });

  const back = (
    <Link href="/runs" className="mb-3 inline-flex items-center gap-1.5 py-1 text-sm font-semibold text-accent hover:underline">
      <ArrowLeft className="size-4" aria-hidden />
      All runs
    </Link>
  );

  if (run.isPending) {
    return (
      <>
        {back}
        <LoadingState label="Loading run" rows={6} />
      </>
    );
  }
  if (run.isError) {
    return (
      <>
        {back}
        <ErrorState error={run.error} onRetry={() => run.refetch()} />
      </>
    );
  }

  const data = run.data;
  const { name, role } = splitSubject(data.subject_label);
  const holder = holderOf(data, tasks, roles);
  const attention = ATTENTION.map((status) => data.steps.find((step) => step.status === status)).find(Boolean);
  const current = data.steps.find((step) => step.step_id === selected) ?? attention ?? data.steps[0];
  const task = attention && tasks.find((entry) => entry.run_id === data.id && entry.step_id === attention.step_id);
  const select = (step: string) => {
    setSelected(step);
    requestAnimationFrame(() => panel.current?.scrollIntoView({ block: "nearest" }));
  };

  return (
    <>
      {back}
      <header className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3.5">
          <Avatar name={name} turn={holder.kind === "you"} className="size-12 text-base" />
          <div className="min-w-0">
            <h1 className="text-[26px] leading-tight md:text-[30px]">{name}</h1>
            <p className="text-sm text-muted-foreground">
              {[role, `${humanize(data.definition_name)} v${data.definition_version}`, `started ${dateTime(data.started_at)}`, `${inr(data.cost_inr)} so far`]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        </div>
        <HolderBadge holder={holder} />
      </header>
      <div className="space-y-4">
        <ProgressTrack done={data.steps_done} total={data.steps_total} holder={holder.kind} />
        {attention && <Situation step={attention} task={task} mine={holder.kind === "you"} now={now} />}
        <RunDocuments run={data} />
        <RunEvaluation run={data} />
        <RunStages steps={data.steps} workflow={data.definition_name} selected={current?.step_id ?? null} onSelect={select} />
        <div ref={panel} className="scroll-my-24 md:scroll-my-6">
          {current && <StepPanel step={current} />}
        </div>
        <LinkedRuns parent={data.parent} kids={data.children} />
        <RunRecord events={data.timeline} />
      </div>
    </>
  );
}
