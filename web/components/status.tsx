// Status is always shown as text as well as colour, so it survives colour blindness and greyscale.
import { Badge, type Tone } from "@/components/ui";
import { humanize } from "@/lib/format";
import type { RunStatus, StepStatus } from "@/lib/types";

const RUN_TONES: Record<RunStatus, Tone> = {
  running: "accent",
  waiting: "turn",
  paused: "warn",
  completed: "good",
  failed: "bad",
  cancelled: "neutral",
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  return <Badge tone={RUN_TONES[status]}>{humanize(status)}</Badge>;
}

export const STEP_TONES: Record<StepStatus, Tone> = {
  PENDING: "neutral",
  READY: "neutral",
  RUNNING: "accent",
  SUCCEEDED: "good",
  WAITING_HUMAN: "turn",
  WAITING_TIMER: "neutral",
  RETRY_SCHEDULED: "warn",
  PARKED: "bad",
  FAILED: "bad",
  PAUSED: "warn",
  SKIPPED: "neutral",
};

export function stepLabel(status: StepStatus): string {
  if (status === "WAITING_HUMAN") return "Waiting for a person";
  if (status === "WAITING_TIMER") return "Waiting for an answer or a date";
  return humanize(status.toLowerCase());
}

export function StepStatusBadge({ status }: { status: StepStatus }) {
  return <Badge tone={STEP_TONES[status]}>{stepLabel(status)}</Badge>;
}
