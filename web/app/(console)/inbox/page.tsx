"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";

import { PersonCard } from "@/components/person-card";
import { DecisionResult, HiddenFacts, OptionInputs, TaskHelp, choiceOf, type Decided } from "@/components/task-parts";
import { Avatar, Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, buttonVariants, inputStyles } from "@/components/ui";
import { DueBadge, ProgressTrack, TaskFacts } from "@/components/work";
import { DueSoon, WorkBoxes } from "@/components/work-boxes";
import { api, errorMessage } from "@/lib/api";
import { askOf, groupByArea, groupByAsk, type AreaWork } from "@/lib/areas";
import { useAuth } from "@/lib/auth";
import { cn, dateTime, humanize, roleLabel, slaLabel } from "@/lib/format";
import type { DecisionOutput, HumanTask } from "@/lib/types";
import { useNow } from "@/lib/use-now";
import { useSubjects, type Subject } from "@/lib/use-subjects";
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

function TaskDetail({ task, subject, now, onDecided }: { task: HumanTask; subject: Subject; now: number; onDecided: (decided: Decided) => void }) {
  const { hasRole } = useAuth();
  const canDecide = hasRole(task.assignee_role);
  const packet = task.context_packet;
  const { applicant, run } = subject;

  return (
    <Card role="region" aria-label="Selected task" className="max-w-3xl space-y-5 p-5 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {subject.name && <Avatar name={subject.name} turn={canDecide} className="size-11 text-sm" />}
          <div className="min-w-0">
            <h1 className="font-sans text-xl leading-snug font-semibold tracking-normal">{task.title}</h1>
            <p className="text-sm text-muted-foreground">
              {[subject.name, subject.detail, !applicant && task.workflow].filter(Boolean).join(", ") || humanize(task.kind)}
            </p>
          </div>
        </div>
        {task.sla_due_at && <DueBadge due={task.sla_due_at} now={now} mine={canDecide} />}
      </div>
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
        <Link href={subject.href} className={cn(buttonVariants({ variant: canDecide ? "primary" : "secondary" }), "max-sm:w-full")}>
          Open {subject.name}
        </Link>
      ) : canDecide ? (
        <DecisionForm task={task} onDecided={onDecided} />
      ) : (
        <p className="rounded-md bg-muted px-4 py-3 text-sm">
          Only someone with the {roleLabel(task.assignee_role)} role can decide this.
        </p>
      )}
      <details className="group border-t border-border pt-4 text-sm">
        <summary className="flex w-fit list-none items-center gap-1.5 text-muted-foreground hover:text-foreground pointer-coarse:min-h-11 [&::-webkit-details-marker]:hidden">
          Why this needs a person
          <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <div className="mt-3 space-y-3 text-muted-foreground">
          <p>
            For {roleLabel(task.assignee_role)}
            {packet.rule && <>. Rule: {packet.rule}</>}
            {task.created_at && <>. Opened {dateTime(task.created_at)}</>}
          </p>
          {run && <ProgressTrack done={run.steps_done} total={run.steps_total} holder={canDecide ? "you" : "person"} />}
          {task.run_id && task.may_open_run !== false && (
            <Link href={`/runs/${task.run_id}`} className="inline-block font-semibold text-accent hover:underline">
              View run
            </Link>
          )}
        </div>
      </details>
    </Card>
  );
}

function BackLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="mb-4 inline-flex items-center gap-1.5 py-1 text-sm font-semibold text-accent hover:underline pointer-coarse:min-h-11">
      <ArrowLeft className="size-4" aria-hidden /> {children}
    </Link>
  );
}

/** Work another person has. Folded, because there is nothing for the reader to do. */
function OtherPeople({ tasks, subjectOf, now, startOpen }: { tasks: HumanTask[]; subjectOf: (task: HumanTask) => Subject; now: number; startOpen?: boolean }) {
  if (tasks.length === 0) return null;
  const late = tasks.filter((task) => slaLabel(task.sla_due_at, now).overdue).length;
  return (
    <section aria-label="With other people">
      <details open={startOpen} className="group overflow-hidden rounded-xl border border-border">
        <summary className="flex list-none items-center gap-2 px-5 py-3.5 text-sm hover:bg-muted [&::-webkit-details-marker]:hidden">
          <span className="font-semibold">With other people</span>
          <span className="text-muted-foreground">{tasks.length}</span>
          {late > 0 && <span className="text-danger">{late} overdue</span>}
          <ChevronDown className="ml-auto size-4 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <ul className="divide-y divide-border border-t border-border bg-surface">
          {tasks.map((task) => {
            const { name } = subjectOf(task);
            return (
              <li key={task.id}>
                <Link href={`/inbox?task=${task.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-muted">
                  <Avatar name={name ?? task.title} />
                  <span className="min-w-0 flex-1 text-sm leading-snug">
                    <span className="block font-semibold">{name ?? task.title}</span>
                    <span className="block text-[13px] text-muted-foreground">
                      {[name && askOf(task), `with ${roleLabel(task.assignee_role)}`].filter(Boolean).join(", ")}
                    </span>
                  </span>
                  {task.sla_due_at && <DueBadge due={task.sla_due_at} now={now} />}
                </Link>
              </li>
            );
          })}
        </ul>
      </details>
    </section>
  );
}

/** Best score first within a job, because scores for different jobs do not compare. Otherwise by deadline. */
function inReadingOrder(tasks: HumanTask[], subjectOf: (task: HumanTask) => Subject): HumanTask[] {
  return [...tasks].sort((a, b) => {
    const [one, two] = [subjectOf(a).applicant, subjectOf(b).applicant];
    if (!one || !two) return 0;
    return one.job_title.localeCompare(two.job_title) || (two.score ?? -1) - (one.score ?? -1);
  });
}

/** An opened box: the people in it, under what each is waiting for. */
function OpenBox({ work, subjectOf, now }: { work: AreaWork; subjectOf: (task: HumanTask) => Subject; now: number }) {
  return (
    <div className="space-y-9">
      <section aria-label="Yours to decide" className="space-y-8">
        {work.mine.length === 0 && <p className="text-muted-foreground">Nothing here is waiting for you.</p>}
        {groupByAsk(work.mine).map(({ title, tasks }) => (
          <div key={title}>
            <h2 className="mb-3 flex items-baseline gap-2 font-semibold">
              {title}
              <span className="font-normal text-muted-foreground">{tasks.length}</span>
            </h2>
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {inReadingOrder(tasks, subjectOf).map((task) => (
                <li key={task.id} className="min-w-0">
                  <PersonCard task={task} subject={subjectOf(task)} now={now} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
      <OtherPeople tasks={work.others} subjectOf={subjectOf} now={now} startOpen={work.mine.length === 0} />
    </div>
  );
}

/** The closed inbox: what is due, a box per area, and one line for what others have. */
function Overview({ areas, mine, others, subjectOf, now }: { areas: AreaWork[]; mine: HumanTask[]; others: HumanTask[]; subjectOf: (task: HumanTask) => Subject; now: number }) {
  return (
    <div className="space-y-9">
      <DueSoon tasks={mine} subjectOf={subjectOf} now={now} />
      <WorkBoxes areas={areas} subjectOf={subjectOf} now={now} />
      <OtherPeople tasks={others} subjectOf={subjectOf} now={now} />
    </div>
  );
}

function InboxContent() {
  const router = useRouter();
  const params = useSearchParams();
  const now = useNow();
  const { query: tasks, all, mine, others } = useTasks(3_000);
  const { runs, subjectOf, taskArea } = useSubjects();
  const [recorded, setRecorded] = useState<Decided | null>(null);

  const areas = groupByArea(mine, others, taskArea);
  const chosen = all.find((task) => task.id === params.get("task"));
  const open = chosen ? undefined : areas.find((area) => area.id === params.get("box"));
  const home = chosen && areas.find((area) => area.id === taskArea(chosen).id);
  // Areas and names come from the runs, so wait for them rather than let boxes jump about.
  const ready = tasks.isSuccess && !runs.isPending;

  return (
    <>
      {chosen ? (
        <BackLink href={home ? `/inbox?box=${encodeURIComponent(home.id)}` : "/inbox"}>{home?.label ?? "Inbox"}</BackLink>
      ) : (
        open && <BackLink href="/inbox">Inbox</BackLink>
      )}
      {!chosen && (
        <PageHeader
          title={open?.label ?? "Inbox"}
          description={open ? undefined : mine.length > 0 ? "Open a box to see who is waiting for you." : undefined}
        />
      )}
      {recorded && !chosen && <DecisionResult key={recorded.task.id} decided={recorded} />}
      {(tasks.isPending || (tasks.isSuccess && runs.isPending)) && <LoadingState label="Loading tasks" />}
      {tasks.isError && <ErrorState error={tasks.error} onRetry={() => tasks.refetch()} />}
      {tasks.data?.length === 0 && (
        <EmptyState title="Nothing waiting" description="New decisions and exceptions will appear here." />
      )}
      {ready && chosen && (
        <TaskDetail
          key={chosen.id}
          task={chosen}
          subject={subjectOf(chosen)}
          now={now}
          onDecided={(decided) => {
            setRecorded(decided);
            // Back to the box while it still holds something for the reader.
            const more = home && home.mine.some((task) => task.id !== chosen.id);
            router.replace(more ? `/inbox?box=${encodeURIComponent(home.id)}` : "/inbox");
          }}
        />
      )}
      {ready && open && <OpenBox work={open} subjectOf={subjectOf} now={now} />}
      {ready && !chosen && !open && all.length > 0 && (
        <Overview areas={areas} mine={mine} others={others} subjectOf={subjectOf} now={now} />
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
