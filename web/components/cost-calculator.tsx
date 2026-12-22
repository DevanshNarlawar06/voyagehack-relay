"use client";

import { useState } from "react";

import { Card } from "@/components/ui";
import { humanize, inr } from "@/lib/format";
import type { MetricsSummary } from "@/lib/types";

/** What a month would cost at volumes the reader types in. TBO's own volumes are not known yet. */
export function CostCalculator({ metrics }: { metrics: MetricsSummary }) {
  const names = Object.keys(metrics.by_workflow);
  const [volumes, setVolumes] = useState<Record<string, string>>({});
  const fixed = Number(metrics.monthly_fixed_inr);
  let runs = 0;
  let variable = 0;
  for (const name of names) {
    const count = Math.max(0, Number(volumes[name] ?? 0) || 0);
    runs += count;
    variable += count * Number(metrics.by_workflow[name].variable_cost_per_workflow_inr ?? 0);
  }
  const total = fixed + variable;
  return (
    <Card className="p-5">
      <h2 className="font-semibold">Estimate a month</h2>
      <p className="mt-1 text-[13px] text-muted-foreground">
        Type how many of each run in a month. Hosting is an estimate until a server is chosen. Usage comes from the runs
        above, at the price of the model they used (the offline stand-in unless a real model is switched on).
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {names.map((name) => (
          <div key={name}>
            <label htmlFor={`volume-${name}`} className="text-sm">
              {humanize(name)} a month
            </label>
            <input
              id={`volume-${name}`}
              type="number"
              min={0}
              step={1}
              inputMode="numeric"
              placeholder="0"
              value={volumes[name] ?? ""}
              onChange={(event) => setVolumes({ ...volumes, [name]: event.target.value })}
              className="mt-1.5 h-10 w-full rounded-md border border-border bg-surface px-3 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base tabular-nums"
            />
          </div>
        ))}
      </div>
      <dl aria-live="polite" className="mt-4 divide-y divide-border text-sm">
        {[
          ["Hosting, fixed", inr(String(fixed))],
          ["Models and usage", inr(String(variable))],
          ["Total a month", inr(String(total))],
          ["Per run, everything included", runs > 0 ? inr(String(total / runs)) : "Enter a volume"],
        ].map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 py-2">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
