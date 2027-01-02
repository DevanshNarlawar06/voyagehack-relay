"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleHelp, Minus, X } from "lucide-react";

import { Badge, Button, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, dateTime } from "@/lib/format";
import type { BusinessResult, CheckResult, RunDetail, RunEvaluation as Evaluation } from "@/lib/types";

export const CHECK_LABELS: Record<string, string> = {
  outcome: "Every step finished",
  business_result: "Result confirmed",
  rules: "Rules followed",
  ai_quality: "AI quality",
  no_duplicates: "No duplicates",
  privacy: "Privacy",
  time_and_cost: "Time and cost",
};

const RESULTS: Record<CheckResult, { label: string; icon: typeof Check; tone: string }> = {
  pass: { label: "Pass", icon: Check, tone: "text-good" },
  fail: { label: "Needs review", icon: X, tone: "text-danger" },
  incomplete: { label: "Not finished", icon: X, tone: "text-danger" },
  unable_to_verify: { label: "Could not be checked", icon: CircleHelp, tone: "text-warn" },
  not_applicable: { label: "Does not apply", icon: Minus, tone: "text-muted-foreground" },
};

export const BUSINESS_RESULTS: Record<BusinessResult, string> = {
  verified: "Result confirmed",
  verified_with_exceptions: "Confirmed, with exceptions",
  not_achieved: "Result not achieved",
  incomplete: "Not finished",
  unable_to_verify: "Could not be checked",
  not_applicable: "No result to check",
};

export function VerdictBadge({ verdict }: { verdict: Evaluation["verdict"] }) {
  return verdict === "pass" ? <Badge tone="good">Pass</Badge> : <Badge tone="warn">Needs review</Badge>;
}

/** Asks a person what they found, or says who already looked. */
function Review({ evaluation }: { evaluation: Evaluation }) {
  const { hasRole } = useAuth();
  const queryClient = useQueryClient();
  const review = useMutation({
    mutationFn: (outcome: "no_problem" | "problem_found") => api.reviewEvaluation(evaluation.run_id, outcome),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["evaluation"] });
      void queryClient.invalidateQueries({ queryKey: ["evaluations"] });
    },
  });
  if (evaluation.review_outcome) {
    return (
      <p className="mt-4 border-t border-border pt-4 text-sm">
        {evaluation.review_outcome === "no_problem" ? "No problem found" : "Problem found"} by{" "}
        {evaluation.reviewed_by ?? "a reviewer"}, {dateTime(evaluation.reviewed_at)}
      </p>
    );
  }
  if (!evaluation.awaiting_review) return null;
  return (
    <div className="mt-4 border-t border-border pt-4">
      <p className="text-sm font-semibold">
        {evaluation.verdict === "pass"
          ? "Picked for a check by a person. Was the AI's work on this run right?"
          : "A person needs to look at this run. What did you find?"}
      </p>
      {hasRole("hr_ops", "hr_admin") ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" disabled={review.isPending} onClick={() => review.mutate("no_problem")}>
            No problem
          </Button>
          <Button size="sm" disabled={review.isPending} onClick={() => review.mutate("problem_found")}>
            Problem found
          </Button>
        </div>
      ) : (
        <p className="mt-1 text-sm text-muted-foreground">Waiting for HR.</p>
      )}
      {review.isError && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {errorMessage(review.error)}
        </p>
      )}
    </div>
  );
}

/** How Relay handled a finished run: seven fixed checks, and a person's review when one is needed. */
export function RunEvaluation({ run }: { run: RunDetail }) {
  const ended = ["completed", "failed", "cancelled"].includes(run.status);
  const query = useQuery({
    queryKey: ["evaluation", run.id],
    queryFn: () => api.evaluation(run.id),
    enabled: ended,
    // The worker scores a run just after it ends.
    refetchInterval: (state) => (state.state.data ? false : 3_000),
  });
  if (!ended) return null;
  const evaluation = query.data;
  return (
    <Card className="p-5" role="region" aria-label="Evaluation">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h2 className="font-semibold">Evaluation</h2>
        {evaluation && <VerdictBadge verdict={evaluation.verdict} />}
        {evaluation?.outcome && <p className="text-sm font-semibold">{BUSINESS_RESULTS[evaluation.outcome]}</p>}
        <p className="text-[13px] text-muted-foreground sm:ml-auto">Checks how Relay handled this run, not the person.</p>
      </div>
      {query.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(query.error)}
        </p>
      )}
      {!evaluation && !query.isError && (
        <p className="mt-3 text-sm text-muted-foreground">
          {query.isPending ? "Loading the evaluation." : "This run has not been evaluated yet."}
        </p>
      )}
      {evaluation && (
        <>
          <ul className="mt-4 grid gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
            {evaluation.checks.map((check) => {
              const { label, icon: Icon, tone } = RESULTS[check.result];
              return (
                <li key={check.check} className="flex gap-2.5 text-sm">
                  <Icon className={cn("mt-0.5 size-4 shrink-0", tone)} role="img" aria-label={label} />
                  <div className="min-w-0">
                    <p className="font-semibold">{CHECK_LABELS[check.check] ?? check.check}</p>
                    {check.reasons.map((reason) => (
                      <p key={reason} className="text-danger">
                        {reason}
                      </p>
                    ))}
                    <p className="text-[13px] text-muted-foreground">{check.note}</p>
                  </div>
                </li>
              );
            })}
          </ul>
          <Review evaluation={evaluation} />
        </>
      )}
    </Card>
  );
}
