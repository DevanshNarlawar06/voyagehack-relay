"use client";

import { Plus } from "lucide-react";

import { StepOwner } from "@/components/agent";
import { cn, roleLabel } from "@/lib/format";
import type { Agent } from "@/lib/types";
import { rowsOf, type DraftStep } from "@/lib/workflow-draft";

/** The workflow as a picture: one row per moment, steps side by side when they run together. */
export function WorkflowCanvas({ steps, agents, selected, onSelect }: {
  steps: DraftStep[];
  agents: Agent[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const nameOf = (step: DraftStep) =>
    step.agent ? (agents.find((agent) => agent.id === step.agent)?.name ?? step.agent) : roleLabel(step.role ?? "");
  return (
    <ol aria-label="Steps in order" className="rounded-xl bg-muted px-3 py-7">
      {rowsOf(steps).map((row, index) => (
        <li key={row[0].id}>
          {index > 0 && <div aria-hidden className="mx-auto h-7 w-0 border-l-2 border-dotted border-agent-ink" />}
          <div className="flex flex-wrap justify-center gap-3">
            {row.map((step) => (
              <button
                key={step.id}
                type="button"
                title={step.does}
                aria-pressed={step.id === selected}
                onClick={() => onSelect(step.id)}
                className={cn(
                  "flex min-h-14 items-center gap-3 rounded-full border-[1.5px] border-transparent bg-surface py-1.5 pr-5 pl-2 text-left leading-tight hover:border-muted-foreground",
                  step.isNew && "border-dashed border-accent",
                  step.id === selected && "border-solid border-accent",
                  step.isRemoved && "opacity-50",
                )}
              >
                <StepOwner agent={step.agent} />
                <span>
                  <span className={cn("block text-[15px] font-semibold", step.isRemoved && "line-through")}>{step.title}</span>
                  <span className="text-[13px] text-muted-foreground">
                    {nameOf(step)}
                    {step.isNew && ", new"}
                    {step.isRemoved && ", taken out"}
                  </span>
                </span>
                {step.isNew && <Plus className="size-4 text-accent" aria-hidden />}
              </button>
            ))}
          </div>
        </li>
      ))}
    </ol>
  );
}
