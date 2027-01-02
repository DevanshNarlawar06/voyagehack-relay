"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Avatar, Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, buttonVariants, inputStyles } from "@/components/ui";
import { DecisionResult, HiddenFacts, OptionInputs, TaskHelp, choiceOf, type Decided } from "@/components/task-parts";
import { DueBadge, ProgressTrack, TaskFacts } from "@/components/work";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, dateTime, humanize, roleLabel, splitSubject } from "@/lib/format";
import type { Applicant, DecisionOutput, HumanTask, RunSummary } from "@/lib/types";
import { useApplicants } from "@/lib/use-applicants";
import { useNow } from "@/lib/use-now";
import { useTasks } from "@/lib/use-tasks";

const RESIGNATION = "employment.resignation.accept";

/** Optional terms a manager may agree when accepting a resignation (exit.v1 reads them). */
function ResignationTerms({
  id,
  releaseDate,
  buyout,
  onReleaseDate,
  onBuyout,
}: {
  id: string;
  releaseDate: string;
  buyout: boolean;
  onReleaseDate: (value: string) => void;
  onBuyout: (value: boolean) => void;
}) {
  return (
    <fieldset className="rounded-md border border-border p-4">
      <legend className="px-1 text-sm font-semibold">Agreed terms (optional)</legend>
      <label className="block text-sm" htmlFor={`release-${id}`}>
        Release date
      </label>
      <input
        id={`release-${id}`}
        type="date"
        value={releaseDate}
        disabled={buyout}
        onChange={(event) => onReleaseDate(event.target.value)}
        className={cn(inputStyles, "mt-1 h-9 px-3")}
      />
      <label className="mt-2 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-accent"
          checked={buyout}
          disabled={releaseDate !== ""}
          onChange={(event) => onBuyout(event.target.checked)}
        />
        Buyout of the notice period agreed
      </label>
      <p className="mt-1 text-xs text-muted-foreground">
        Leave both empty to follow the notice period. A release date and a buyout cannot both be set.
      </p>
    </fieldset>
  );
}

function DecisionForm({ task, onDecided }: { task: HumanTask; onDecided: (decided: Decided) => void }) {
  const client = useQueryClient();
  const [option, setOption] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [releaseDate, setReleaseDate] = useState("");
  const [buyout, setBuyout] = useState(false);
  const [filled, setFilled] = useState<Record<string, string>>({});
  const isResignation = task.action === RESIGNATION;
  const suggested = task.context_packet.suggested_option;
  const chosen = option === null ? null : choiceOf(task, option);
  const inputs = (task.context_packet.inputs ?? []).filter((input) => input.for_option === option);
  const incomplete = inputs.some((input) => input.required && !filled[input.name]?.trim());
  const decide = useMutation({
    mutationFn: (args: { option: string; reason: string }) => {
      const output: DecisionOutput = {};
      if (isResignation && releaseDate) output.release_date = releaseDate;
      if (isResignation && buyout) output.buyout_agreed = true;
      for (const input of inputs) {
        const value = filled[input.name]?.trim();
        if (value) output[input.name] = value;
      }
      return api.decideTask(task.id, args.option, args.reason, output);
    },
    onSuccess: (_, args) => {
      void client.invalidateQueries({ queryKey: ["tasks"] });
      void client.invalidateQueries({ queryKey: ["runs"] });
      void client.invalidateQueries({ queryKey: ["hires"] });
      onDecided({ task, label: choiceOf(task, args.option).label });
    },
  });
  const reasonRequired = chosen?.needs_reason ?? false;

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (option) decide.mutate({ option, reason });
      }}
    >
      <div className="flex flex-wrap gap-2" role="group" aria-label={`Options for ${task.title}`}>
        {task.options.map((candidate) => (
          <Button
            key={candidate}
            variant={option === candidate ? "primary" : "secondary"}
            aria-pressed={option === candidate}
            className={cn("max-sm:w-full", suggested === candidate && option !== candidate && "border-accent text-accent")}
            onClick={() => setOption(candidate)}
          >
            {choiceOf(task, candidate).label}
            {suggested === candidate && " (suggested)"}
          </Button>
        ))}
      </div>
      {chosen?.effect && <p className="text-sm text-muted-foreground">{chosen.effect}</p>}
      {option && isResignation && (
        <ResignationTerms
          id={task.id}
          releaseDate={releaseDate}
          buyout={buyout}
          onReleaseDate={setReleaseDate}
          onBuyout={setBuyout}
        />
      )}
      <OptionInputs
        id={task.id}
        inputs={inputs}
        values={filled}
        onChange={(name, value) => setFilled((current) => ({ ...current, [name]: value }))}
      />
      {option && (
        <div>
          <label className="block text-sm font-semibold" htmlFor={`reason-${task.id}`}>
            Reason{reasonRequired ? "" : " (optional)"}
          </label>
          <textarea
            id={`reason-${task.id}`}
            rows={2}
            value={reason}
            required={reasonRequired}
            onChange={(event) => setReason(event.target.value)}
            className={cn(inputStyles, "mt-1.5 w-full px-3 py-2")}
          />
          <Button
            type="submit"
            variant="primary"
            className="mt-2 max-sm:w-full"
            disabled={decide.isPending || incomplete || (reasonRequired && !reason.trim())}
          >
            Record decision: {chosen?.label}
          </Button>
        </div>
      )}
      {decide.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(decide.error)}
        </p>
      )}
    </form>
  );
}

function TaskDetail({
  task,
  run,
  applicant,
  now,
  onDecided,
}: {
  task: HumanTask;
  run?: RunSummary;
  applicant?: Applicant;
  now: number;
  onDecided: (decided: Decided) => void;
}) {
  const { hasRole } = useAuth();
  const canDecide = hasRole(task.assignee_role);
  const packet = task.context_packet;
  const subject = applicant ? { name: applicant.name, role: applicant.job_title } : task.subject
      ? splitSubject(task.subject)
      : run && splitSubject(run.subject_label);

  return (
    <Card role="region" aria-label="Selected task" className="space-y-5 p-5 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {subject && <Avatar name={subject.name} turn={canDecide} className="size-11 text-sm" />}
          <div className="min-w-0">
            <h2 className="text-xl leading-snug font-semibold">{task.title}</h2>
            <p className="text-sm text-muted-foreground">
              {[subject?.name, subject?.role, task.workflow ?? humanize(task.kind)].filter(Boolean).join(", ")}
            </p>
          </div>
        </div>
        <DueBadge due={task.sla_due_at} now={now} mine={canDecide} />
      </div>
      {run && <ProgressTrack done={run.steps_done} total={run.steps_total} holder={canDecide ? "you" : "person"} />}
      <div className="text-sm">
        <p>
          {packet.from_analysis && (
            <span className="mr-2">
              <Badge tone="accent">Analysis</Badge>
            </span>
          )}
          {applicant ? "Their resume, the score and every step so far are on their page." : packet.summary}
        </p>
        {packet.likely_cause && <p className="mt-1.5 text-muted-foreground">Likely cause: {packet.likely_cause}</p>}
      </div>
      {!applicant && <TaskHelp task={task} />}
      {!applicant && <TaskFacts facts={packet.facts} />}
      {!applicant && canDecide && <HiddenFacts task={task} />}
      {applicant ? (
        <Link href={`/hiring/${applicant.ref}`} className={cn(buttonVariants({ variant: canDecide ? "primary" : "secondary" }), "max-sm:w-full")}>
          Open {applicant.name}
        </Link>
      ) : canDecide ? (
        <DecisionForm task={task} onDecided={onDecided} />
      ) : (
        <p className="rounded-md bg-muted px-4 py-3 text-sm">
          Only someone with the {roleLabel(task.assignee_role)} role can decide this.
        </p>
      )}
      <p className="text-[13px] text-muted-foreground">
        For {roleLabel(task.assignee_role)}
        {packet.rule && <>. Rule: {packet.rule}</>}
        {task.created_at && <>. Opened {dateTime(task.created_at)}</>}
        {task.run_id && task.may_open_run !== false && (
          <>
            {". "}
            <Link href={`/runs/${task.run_id}`} className="font-semibold text-accent hover:underline">
              View run
            </Link>
          </>
        )}
      </p>
    </Card>
  );
}

function TaskList({
  title,
  empty,
  tasks,
  runs,
  applicantOf,
  current,
  now,
  mine = false,
}: {
  title: string;
  empty?: string;
  tasks: HumanTask[];
  runs: RunSummary[];
  applicantOf: (task: HumanTask) => Applicant | undefined;
  current: string | null;
  now: number;
  mine?: boolean;
}) {
  if (tasks.length === 0 && !empty) return null;
  return (
    <section aria-label={title}>
      <h2 className="mb-1.5 px-1 font-semibold">{title}</h2>
      {tasks.length === 0 && <p className="px-1 py-2 text-sm text-muted-foreground">{empty}</p>}
      <ul className="space-y-1">
        {tasks.map((task) => {
          const run = runs.find((candidate) => candidate.id === task.run_id);
          const applicant = applicantOf(task);
          const about = task.subject ?? run?.subject_label;
          const name = applicant?.name ?? (about ? splitSubject(about).name : task.title);
          return (
            <li key={task.id}>
              <Link
                href={`/inbox?task=${task.id}`}
                aria-current={task.id === current ? "true" : undefined}
                className={cn(
                  "flex gap-3 rounded-lg p-3 hover:bg-muted max-lg:border max-lg:border-border max-lg:bg-surface",
                  task.id === current && "lg:bg-accent-tint",
                )}
              >
                <Avatar name={name} turn={mine} />
                <span className="min-w-0 flex-1 text-sm leading-snug">
                  <span className="block font-semibold">{task.title}</span>
                  <span className="mb-1.5 block text-[13px] text-muted-foreground">
                    {[(about || applicant) && name, !mine && `with ${roleLabel(task.assignee_role)}`].filter(Boolean).join(", ") || humanize(task.kind)}
                  </span>
                  <DueBadge due={task.sla_due_at} now={now} mine={mine} />
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function InboxContent() {
  const router = useRouter();
  const requested = useSearchParams().get("task");
  const now = useNow();
  const { query: tasks, all, mine, others } = useTasks(3_000);
  // Names only. A role that may not read runs still gets its tasks.
  const runs = useQuery({ queryKey: ["runs", undefined, undefined], queryFn: () => api.runs(), retry: false });
  const { applicantOf } = useApplicants();
  const [recorded, setRecorded] = useState<Decided | null>(null);

  const chosen = all.find((task) => task.id === requested);
  const current = chosen ?? mine[0] ?? others[0];
  const list = runs.data ?? [];

  return (
    <>
      <PageHeader
        title="Inbox"
        description="Decisions and exceptions waiting for a person, with the context to make them."
      />
      {recorded && <DecisionResult key={recorded.task.id} decided={recorded} />}
      {tasks.isPending && <LoadingState label="Loading tasks" />}
      {tasks.isError && <ErrorState error={tasks.error} onRetry={() => tasks.refetch()} />}
      {tasks.data?.length === 0 && (
        <EmptyState title="Nothing waiting" description="New decisions and exceptions will appear here." />
      )}
      {current && (
        <div className="grid items-start gap-6 lg:grid-cols-[19rem_1fr]">
          {/* Phones show the list, then the task you open. Wider screens show both. */}
          <div className={cn("space-y-6", chosen && "max-lg:hidden")}>
            <TaskList title="Yours to decide" empty="Nothing is waiting for you." tasks={mine} runs={list} applicantOf={applicantOf} current={current.id} now={now} mine />
            <TaskList title="Waiting on other people" tasks={others} runs={list} applicantOf={applicantOf} current={current.id} now={now} />
          </div>
          <div className={cn("min-w-0", !chosen && "max-lg:hidden")}>
            <Link href="/inbox" className="mb-3 inline-flex items-center gap-1.5 py-2 text-sm font-semibold text-accent lg:hidden">
              <ArrowLeft className="size-4" aria-hidden /> All tasks
            </Link>
            <TaskDetail
              key={current.id}
              task={current}
              applicant={applicantOf(current)}
              run={list.find((run) => run.id === current.run_id)}
              now={now}
              onDecided={(decided) => {
                setRecorded(decided);
                router.replace("/inbox");
              }}
            />
          </div>
        </div>
      )}
    </>
  );
}

export default function InboxPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading tasks" />}>
      <InboxContent />
    </Suspense>
  );
}
