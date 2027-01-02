"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { CHECK_LABELS, VerdictBadge } from "@/components/run-evaluation";
import { Card, ErrorState, LoadingState } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize } from "@/lib/format";
import type { EvaluationTotals as Totals } from "@/lib/types";

function failures(totals: Totals): string {
  const failed = Object.entries(totals.failed_checks).sort((a, b) => b[1] - a[1]);
  return failed.length ? failed.map(([check, runs]) => `${CHECK_LABELS[check] ?? check} (${runs})`).join(", ") : "None";
}

function confirmed(totals: Totals): string {
  const results = totals.results ?? {};
  const exceptions = results.verified_with_exceptions ?? 0;
  const count = (results.verified ?? 0) + exceptions;
  return exceptions ? `${count} (${exceptions} with exceptions)` : String(count);
}

function Waiting() {
  const waiting = useQuery({
    queryKey: ["evaluations", "awaiting"],
    queryFn: () => api.evaluationsAwaitingReview(),
    refetchInterval: 10_000,
  });
  if (waiting.isError) return <ErrorState error={waiting.error} onRetry={() => waiting.refetch()} />;
  if (!waiting.data?.length) return null;
  return (
    <div className="border-t border-border px-5 py-4">
      <h3 className="text-sm font-semibold">Waiting for a person</h3>
      <ul className="mt-2 divide-y divide-border">
        {waiting.data.map((row) => (
          <li key={row.run_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
            <Link href={`/runs/${row.run_id}`} className="font-semibold text-accent hover:underline">
              {row.subject_label}
            </Link>
            <span className="text-muted-foreground">{humanize(row.definition_name)}</span>
            <VerdictBadge verdict={row.verdict} />
            <span className="text-[13px] text-muted-foreground sm:ml-auto">
              {row.failed_checks.map((check) => CHECK_LABELS[check] ?? check).join(", ") || "AI check"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** How finished runs were evaluated: totals by workflow, and the ones a person has to look at. */
export function EvaluationTotals() {
  const summary = useQuery({
    queryKey: ["evaluations", "summary"],
    queryFn: () => api.evaluationSummary(),
    refetchInterval: 10_000,
  });
  if (summary.isPending) return <LoadingState label="Loading evaluations" rows={2} />;
  if (summary.isError) return <ErrorState error={summary.error} onRetry={() => summary.refetch()} />;
  const data = summary.data;
  if (data.evaluated === 0) return null;
  return (
    <Card role="region" aria-label="Run evaluations">
      <div className="px-5 pt-5">
        <h2 className="font-semibold">Run evaluations</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {data.passed} of {data.evaluated} finished runs passed all checks. A person also checks {data.ai_sample_percent}% of
          passing runs that used AI.
        </p>
      </div>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-muted-foreground">
            <tr>
              {["Workflow", "Evaluated", "Result confirmed", "Passed", "Needs review", "Waiting for a person", "Problems found", "Failed checks"].map((h) => (
                <th key={h} scope="col" className="px-5 py-3 font-normal">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border tabular-nums">
            {Object.entries(data.by_workflow).map(([name, row]) => (
              <tr key={name}>
                <th scope="row" className="px-5 py-3 text-left font-semibold">
                  {humanize(name)}
                </th>
                <td className="px-5 py-3">{row.evaluated}</td>
                <td className="px-5 py-3">{confirmed(row)}</td>
                <td className="px-5 py-3">{row.passed}</td>
                <td className="px-5 py-3">{row.needs_review}</td>
                <td className="px-5 py-3">{row.awaiting_review}</td>
                <td className="px-5 py-3">{row.problems_found}</td>
                <td className="px-5 py-3">{failures(row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Waiting />
    </Card>
  );
}
