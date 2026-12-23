// Invented evaluations for the demo runs, in the shape the API returns.
import type {
  EvaluationRow,
  EvaluationSummary,
  EvaluationTotals,
  ReviewOutcome,
  RunDetail,
  RunEvaluation,
} from "@/lib/types";

const SAMPLED = "run-0028";

export function demoEvaluation(run: RunDetail): RunEvaluation | null {
  if (!run.completed_at && run.status !== "failed") return null;
  if (!["completed", "failed"].includes(run.status)) return null;
  const broken = run.steps.find((step) => step.status === "FAILED");
  const done = run.steps.filter((step) => step.status === "SUCCEEDED").length;
  const outside = run.steps.filter((step) => step.kind === "connector" && step.status === "SUCCEEDED").length;
  const ai = run.steps.filter((step) => step.kind === "skill" && step.status === "SUCCEEDED").length;
  const name = broken?.step_id.replaceAll("_", " ") ?? "";
  return {
    run_id: run.id,
    verdict: broken ? "needs_review" : "pass",
    checks: [
      {
        check: "outcome",
        result: broken ? "fail" : "pass",
        note: `${done} of ${run.steps.length} steps finished${broken ? "" : ", 0 not needed"}.`,
        reasons: broken ? [`${name.charAt(0).toUpperCase()}${name.slice(1)} failed.`] : [],
      },
      { check: "rules", result: "pass", note: `${done} steps checked, 0 reserved decisions.`, reasons: [] },
      { check: "ai_quality", result: "pass", note: `${ai} AI steps finished, 0 corrected by a person.`, reasons: [] },
      { check: "no_duplicates", result: "pass", note: `${outside} outside actions recorded.`, reasons: [] },
      { check: "privacy", result: "pass", note: `${ai} messages to the AI model checked.`, reasons: [] },
      { check: "time_and_cost", result: "pass", note: "0.7 working hours, ₹0.13.", reasons: [] },
    ],
    sampled: run.id === SAMPLED,
    awaiting_review: Boolean(broken) || run.id === SAMPLED,
    evaluated_at: run.completed_at ?? run.started_at,
    evaluator_version: 1,
    settings_version: 1,
    review_outcome: null,
    reviewed_by: null,
    reviewed_at: null,
  };
}

/** The demo's evaluations, kept in the page so a review shows up everywhere. */
export function createDemoEvaluations(runs: RunDetail[], reviewer: () => string) {
  const rows = new Map(runs.flatMap((run) => {
    const row = demoEvaluation(run);
    return row ? [[run.id, row] as const] : [];
  }));
  return {
    one: (id: string) => rows.get(id) ?? null,
    waiting: (): EvaluationRow[] =>
      runs.flatMap((run) => {
        const row = rows.get(run.id);
        if (!row?.awaiting_review) return [];
        return [
          {
            run_id: run.id,
            definition_name: run.definition_name,
            subject_label: run.subject_label,
            verdict: row.verdict,
            sampled: row.sampled,
            failed_checks: row.checks.filter((c) => c.result === "fail").map((c) => c.check),
            evaluated_at: row.evaluated_at,
          },
        ];
      }),
    review: (id: string, outcome: ReviewOutcome) => {
      const row = rows.get(id);
      if (!row?.awaiting_review) throw new Error("This run is not waiting for a review.");
      Object.assign(row, {
        awaiting_review: false,
        review_outcome: outcome,
        reviewed_by: reviewer(),
        reviewed_at: new Date().toISOString(),
      });
      return row;
    },
    summary: (): EvaluationSummary => {
      // The demo's metrics speak of 26 finished runs; only some have a page to open.
      const reviewed = [...rows.values()];
      const onboarding: EvaluationTotals = {
        evaluated: 21,
        passed: 20,
        needs_review: 1,
        awaiting_review: reviewed.filter((row) => row.awaiting_review).length,
        problems_found: reviewed.filter((row) => row.review_outcome === "problem_found").length,
        failed_checks: { outcome: 1 },
      };
      const exit: EvaluationTotals = {
        evaluated: 5,
        passed: 5,
        needs_review: 0,
        awaiting_review: 0,
        problems_found: 0,
        failed_checks: {},
      };
      return {
        ...onboarding,
        evaluated: onboarding.evaluated + exit.evaluated,
        passed: onboarding.passed + exit.passed,
        by_workflow: { exit, onboarding },
        ai_sample_percent: 10,
      };
    },
  };
}
