import { Check, Clock, Hand, Loader, Pause, RotateCw, SkipForward, X, type LucideIcon } from "lucide-react";

import { stepLabel } from "@/components/status";
import { Card } from "@/components/ui";
import { cn, humanize } from "@/lib/format";
import { stagesOf } from "@/lib/stages";
import type { Step, StepStatus } from "@/lib/types";

const LOOK: Record<StepStatus, { icon: LucideIcon | null; mark: string; row?: string; showLabel?: boolean }> = {
  SUCCEEDED: { icon: Check, mark: "bg-accent-tint text-accent" },
  PENDING: { icon: null, mark: "border-[1.5px] border-dashed border-muted-foreground", row: "text-muted-foreground" },
  READY: { icon: null, mark: "border-[1.5px] border-muted-foreground" },
  RUNNING: { icon: Loader, mark: "bg-accent-foreground text-accent", row: "bg-accent text-accent-foreground font-semibold hover:bg-accent/90", showLabel: true },
  WAITING_HUMAN: { icon: Hand, mark: "bg-turn-foreground text-turn", row: "bg-turn text-turn-foreground font-semibold hover:bg-turn/85", showLabel: true },
  WAITING_TIMER: { icon: Clock, mark: "bg-turn-tint text-turn-ink", row: "bg-turn-tint text-turn-ink", showLabel: true },
  RETRY_SCHEDULED: { icon: RotateCw, mark: "bg-warn/15 text-warn", row: "bg-warn/10 text-warn font-semibold", showLabel: true },
  PAUSED: { icon: Pause, mark: "bg-warn/15 text-warn", row: "bg-warn/10 text-warn font-semibold", showLabel: true },
  PARKED: { icon: X, mark: "bg-danger text-danger-foreground", row: "bg-danger/10 text-danger font-semibold", showLabel: true },
  FAILED: { icon: X, mark: "bg-danger text-danger-foreground", row: "bg-danger/10 text-danger font-semibold", showLabel: true },
  SKIPPED: { icon: SkipForward, mark: "bg-muted text-muted-foreground", row: "text-muted-foreground", showLabel: true },
};

function StepButton({ step, selected, onSelect }: { step: Step; selected: boolean; onSelect: (id: string) => void }) {
  const look = LOOK[step.status];
  const Icon = look.icon;
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(step.step_id)}
        aria-pressed={selected}
        data-status={step.status}
        className={cn(
          "flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left text-sm hover:bg-muted pointer-coarse:min-h-11",
          look.row,
          selected && "ring-2 ring-accent ring-offset-1 ring-offset-surface",
        )}
      >
        <span className={cn("grid size-5 shrink-0 place-items-center rounded-full", look.mark)} aria-hidden>
          {Icon && <Icon className="size-3" strokeWidth={2.8} />}
        </span>
        <span className="min-w-0 leading-snug">
          {humanize(step.step_id)}
          <span className={cn(look.showLabel ? "block text-xs font-normal" : "sr-only")}>{stepLabel(step.status)}</span>
        </span>
      </button>
    </li>
  );
}

/** Every step of a run, in stages. Selecting one shows why it did what it did. */
export function RunStages({
  steps,
  workflow,
  selected,
  onSelect,
}: {
  steps: Step[];
  workflow: string;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const list = (members: Step[]) => (
    <ul className="-mx-2.5 space-y-0.5">
      {members.map((step) => (
        <StepButton key={step.step_id} step={step} selected={selected === step.step_id} onSelect={onSelect} />
      ))}
    </ul>
  );
  return (
    <div className="flex flex-wrap items-stretch gap-4">
      {stagesOf(steps, workflow).map((stage, index) => (
        <Card
          key={index}
          role="group"
          aria-label={stage.title}
          className={cn("min-w-0 p-5", stage.parallel ? "flex-[2_1_24rem]" : "flex-[1_1_14rem]")}
        >
          <div className="mb-2.5 flex items-baseline justify-between gap-3">
            <h2 className="font-semibold">{stage.title}</h2>
            <span className="text-[13px] whitespace-nowrap text-muted-foreground">
              {stage.steps.filter((step) => step.status === "SUCCEEDED").length} of {stage.steps.length}
            </span>
          </div>
          {stage.parallel ? (
            <div className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
              {stage.lanes.map((lane) => (
                <div key={lane.team}>
                  <h3 className="mb-1 border-b border-border pb-1.5 text-[13px] text-muted-foreground">{lane.team}</h3>
                  {list(lane.steps)}
                </div>
              ))}
            </div>
          ) : (
            list(stage.steps)
          )}
        </Card>
      ))}
    </div>
  );
}
