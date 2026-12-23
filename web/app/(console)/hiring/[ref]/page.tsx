"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CircleCheck } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { StepOwner } from "@/components/agent";
import { ApplicantDecision } from "@/components/applicant-decision";
import { Badge, Button, Card, ErrorState, LoadingState, buttonVariants } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, dateTime, roleLabel } from "@/lib/format";
import { STAGES, askOf, optionWords, pointsOf } from "@/lib/hiring";
import type { Agent, ApplicantPage, HiringStep, StepStatus } from "@/lib/types";
import { useHideNames } from "@/lib/use-hide-names";

const DONE: StepStatus[] = ["SUCCEEDED"];
const LATER: StepStatus[] = ["PENDING", "READY"];

const stateOf = (step: HiringStep) =>
  DONE.includes(step.status) ? "Done" : LATER.includes(step.status) ? "Later" : step.status === "FAILED" || step.status === "PARKED" ? "Stuck" : "Now";

const LEVELS = { clear: "Clear", some: "Some", none: "None" };

function ProofTable({ page, chosen, onChoose }: { page: ApplicantPage; chosen: string | null; onChoose: (quote: string | null) => void }) {
  if (page.score_hidden) {
    return <p className="mt-4 text-sm text-muted-foreground">The score stays hidden until you send your interview notes, so it does not sway you.</p>;
  }
  if (page.proof.length === 0) return <p className="mt-4 text-sm text-muted-foreground">There is no score yet.</p>;
  const points = page.proof.map(pointsOf);
  const got = points.reduce((sum, row) => sum + row.got, 0);
  const of = points.reduce((sum, row) => sum + row.of, 0);
  return (
    <div className="mt-4">
      <p className="text-sm text-muted-foreground">Choose a line to see it in the resume.</p>
      <table className="mt-2 w-full text-[15px]">
        <caption className="sr-only">How the score was made</caption>
        <thead>
          <tr className="text-left text-[13px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-normal">What the job needs</th>
            <th scope="col" className="py-2 pr-3 font-normal">Proof</th>
            <th scope="col" className="py-2 text-right font-normal">Points</th>
          </tr>
        </thead>
        <tbody>
          {page.proof.map((row, index) => {
            const active = Boolean(row.quote) && row.quote === chosen;
            return (
              <tr key={row.text} className={cn("border-t border-border align-top", active && "bg-muted")}>
                <th scope="row" className="py-2.5 pr-3 text-left font-normal">
                  {row.quote ? (
                    <button type="button" aria-pressed={active} onClick={() => onChoose(active ? null : row.quote)} className="text-left underline decoration-border underline-offset-4 hover:decoration-current">
                      {row.text}
                    </button>
                  ) : (
                    row.text
                  )}
                  {row.must_have && <span className="ml-2 text-[13px] whitespace-nowrap text-muted-foreground">must have</span>}
                  <span className="mt-0.5 block text-[13px] text-muted-foreground">{row.quote ?? "Nothing found. Worth asking about."}</span>
                </th>
                <td className="py-2.5 pr-3 text-sm">{LEVELS[row.level]}</td>
                <td className="py-2.5 text-right whitespace-nowrap tabular-nums">
                  {points[index].got} of {points[index].of}
                </td>
              </tr>
            );
          })}
          <tr className="border-t border-border font-semibold">
            <th scope="row" className="py-2.5 text-left">Total</th>
            <td />
            <td className="py-2.5 text-right whitespace-nowrap tabular-nums">{got} of {of}</td>
          </tr>
        </tbody>
      </table>
      <p className="mt-2 text-[13px] text-muted-foreground">
        {got} divided by {of} is {page.score} out of 100. High importance is worth 3 points, medium 2 and low 1. Some proof earns half.
      </p>
    </div>
  );
}

function StepDetail({ page, step, agents, chosen, onChoose }: {
  page: ApplicantPage;
  step: HiringStep;
  agents: Agent[];
  chosen: string | null;
  onChoose: (quote: string | null) => void;
}) {
  const agent = agents.find((row) => row.id === step.agent);
  const decision = page.decisions.find((row) => row.title === step.title);
  const lines: [string, string][] = [
    ["Was given", step.sees.join(", ")],
    ["Never sees", agent?.never_sees ?? ""],
    ["Passes on", step.passes_on.join(", ")],
  ];
  return (
    <Card className="p-5" role="region" aria-label="What this step did">
      <div className="flex items-center gap-3">
        <StepOwner agent={step.agent} busy={stateOf(step) === "Now"} />
        <div>
          <h2 className="text-lg leading-tight font-semibold">{step.title}</h2>
          <p className="text-sm text-muted-foreground">{agent ? `${agent.name}. ${agent.how}` : decision ? decision.by : roleLabel(step.role ?? "")}</p>
        </div>
      </div>
      <p className="mt-4 text-[15px]">{step.does}</p>
      {decision && (
        <div className="mt-3 rounded-md bg-muted px-4 py-3 text-[15px]">
          <p>
            <span className="font-semibold">{optionWords(decision.option)}</span>, by {decision.by}
            {decision.at && `, ${dateTime(decision.at)}`}
          </p>
          {(decision.notes ?? decision.reason) && <p className="mt-1">“{decision.notes ?? decision.reason}”</p>}
        </div>
      )}
      {page.interview && ["plan_interview", "book_interview"].includes(step.id) && (
        <p className="mt-3 text-[15px]">
          Interview: <span className="font-semibold">{page.interview}</span>
        </p>
      )}
      {["compare", "add_up_score", "shortlist", "final_choice"].includes(step.id) && <ProofTable page={page} chosen={chosen} onChoose={onChoose} />}
      <dl className="mt-5 border-t border-border text-sm">
        {lines
          .filter(([, value]) => value)
          .map(([label, value]) => (
            <div key={label} className="grid gap-x-4 border-b border-border py-2.5 sm:grid-cols-[6.5rem_1fr]">
              <dt className="text-muted-foreground">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
    </Card>
  );
}

function Resume({ page, seen, chosen }: { page: ApplicantPage; seen: boolean; chosen: string | null }) {
  const quotes = page.proof.map((row) => row.quote?.toLowerCase()).filter((quote): quote is string => Boolean(quote));
  const text = (seen ? page.resume_seen : page.resume) ?? "";
  const lines = text.split("\n").filter((line) => line.trim());
  const isHeading = (line: string) => /^(summary|profile|experience|work experience|skills|education|languages|projects|certifications)$/i.test(line.trim());
  return (
    <div className="rounded-[3px] border border-border bg-surface p-6 text-[15px] leading-relaxed">
      {lines.map((line, index) => {
        const bare = line.replace(/^[\s•*-]+/, "").toLowerCase();
        const proof = quotes.find((quote) => bare.includes(quote) || (bare.length > 12 && quote.includes(bare)));
        if (!seen && index === 0) return <p key={index} className="mb-2 font-serif text-[28px] leading-tight">{line}</p>;
        if (isHeading(line)) return <h3 key={index} className="mt-5 mb-1.5 border-b border-border pb-1 text-sm font-semibold">{line}</h3>;
        return (
          <p key={index} className="mb-1">
            {proof ? (
              <mark className={cn("box-decoration-clone rounded-[2px] px-1 py-0.5", proof === chosen?.toLowerCase() ? "bg-turn text-turn-foreground" : "bg-turn-tint text-foreground")}>
                {line}
              </mark>
            ) : (
              line
            )}
          </p>
        );
      })}
      {quotes.length > 0 && <p className="mt-5 text-[13px] text-muted-foreground">Shaded lines are the proof Gauge used.</p>}
    </div>
  );
}

export default function ApplicantPageView() {
  const { ref } = useParams<{ ref: string }>();
  const { hasRole } = useAuth();
  const [hideNames] = useHideNames();
  const [selected, setSelected] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [seen, setSeen] = useState(false);
  const [recorded, setRecorded] = useState<string | null>(null);
  const query = useQuery({ queryKey: ["applicant", ref], queryFn: () => api.applicant(ref), refetchInterval: 4_000 });
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api.agents(), retry: false, staleTime: Infinity });
  if (query.isPending) return <LoadingState label="Loading this person" rows={6} />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;

  const page = query.data;
  // Steps that were not needed for this person say nothing about them.
  const steps = page.steps.filter((step) => step.status !== "SKIPPED");
  const now = steps.find((step) => stateOf(step) === "Now" || stateOf(step) === "Stuck");
  const scored = page.stage === "shortlist" ? steps.find((step) => step.id === "compare") : undefined;
  const step = steps.find((row) => row.id === selected) ?? scored ?? now ?? steps.filter((row) => stateOf(row) === "Done").at(-1) ?? steps[0];
  const nameless = hideNames && (page.stage === "reading" || page.stage === "shortlist");
  const stage = STAGES[page.stage];
  const ask = askOf(page.stage);
  const showSeen = seen || nameless;

  return (
    <>
      <Link href={`/hiring?job=${page.job_ref}`} className="mb-3 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> Hiring
      </Link>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[34px] leading-[1.05] md:text-[44px]">{nameless ? "Applicant" : page.name}</h1>
          <p className="mt-2 flex flex-wrap items-center gap-2.5 text-[15px] text-muted-foreground">
            {page.job_title} <Badge tone={stage.tone}>{stage.label}</Badge>
          </p>
        </div>
        {page.score !== null && (
          <p className="flex items-baseline gap-3">
            <span className="font-serif text-[64px] leading-none">{page.score}</span>
            <span className="text-sm text-muted-foreground">out of 100</span>
          </p>
        )}
      </header>
      {recorded && (
        <p role="status" className="mb-5 flex items-center gap-2 rounded-lg bg-agent-tint px-4 py-3 text-sm font-semibold text-agent-ink">
          <CircleCheck className="size-[18px] shrink-0" aria-hidden /> {recorded}
        </p>
      )}
      {ask && page.open_task_id && (
        <ApplicantDecision
          key={page.open_task_id}
          ask={ask}
          taskId={page.open_task_id}
          onDone={(message) => {
            setRecorded(message);
            setSelected(null);
          }}
        />
      )}
      {page.stage === "offer" && hasRole("hr_admin", "hr_ops") && (
        <Card className="mb-6 flex flex-wrap items-center justify-between gap-4 p-5">
          <div>
            <h2 className="text-lg font-semibold">{page.manager_name} chose this person</h2>
            <p className="mt-1 text-sm text-muted-foreground">Prepare the offer. An offer approver checks the pay before anyone joins.</p>
          </div>
          <Link href={`/hires?add=1&application=${page.ref}`} className={buttonVariants({ variant: "primary" })}>
            Prepare the offer
          </Link>
        </Card>
      )}
      <div className="grid items-start gap-5 md:grid-cols-[13.5rem_minmax(0,1fr)] xl:grid-cols-[13.5rem_minmax(0,1.05fr)_minmax(0,1fr)]">
        <div role="group" aria-label="Steps" className="grid gap-0.5">
          {steps.map((row) => {
            const state = stateOf(row);
            return (
              <button
                key={row.id}
                type="button"
                aria-pressed={row.id === step?.id}
                onClick={() => setSelected(row.id)}
                className={cn("flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-left leading-tight hover:bg-muted", row.id === step?.id && "bg-muted")}
              >
                <StepOwner agent={row.agent} busy={state === "Now"} className={cn("size-8", state === "Later" && "opacity-40")} />
                <span className={cn("text-[15px]", state === "Later" && "text-muted-foreground")}>
                  {row.title}
                  <span className={cn("block text-[13px] text-muted-foreground", state === "Stuck" && "text-danger")}>{state}</span>
                </span>
              </button>
            );
          })}
        </div>
        {step && <StepDetail page={page} step={step} agents={agents.data ?? []} chosen={chosen} onChoose={setChosen} />}
        <section aria-label="Resume" className="max-xl:md:col-span-2">
          <div className="mb-2.5 flex items-center justify-between gap-3">
            <h2 className="font-semibold">Resume</h2>
            {page.resume && !nameless && (
              <Button size="sm" aria-pressed={seen} onClick={() => setSeen(!seen)}>
                {seen ? "Show as sent" : "Show what Folio saw"}
              </Button>
            )}
          </div>
          {page.resume ? <Resume page={page} seen={showSeen} chosen={chosen} /> : <p className="text-sm text-muted-foreground">The resume is not available.</p>}
        </section>
      </div>
    </>
  );
}
