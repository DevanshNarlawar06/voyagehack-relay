// Lays HR's unsaved-to-live changes over a workflow's steps, the same way the server builds them.
import type { AddedStep, WorkflowChanges, WorkflowStep } from "@/lib/types";

export const NO_CHANGES: WorkflowChanges = { settings: {}, removed: [], added: [] };

export interface DraftStep extends WorkflowStep {
  isNew: boolean;
  isRemoved: boolean;
}

const BLOCK_TITLES: Record<AddedStep["block"], string> = {
  wait: "Wait",
  check: "Extra check",
  message: "Send a message",
};

/** An added step in a few words. */
export function describeAdded(step: AddedStep, messageTo: string | null): string {
  if (step.block === "wait") return `Waits ${step.days} ${step.days === 1 ? "day" : "days"} before going on.`;
  if (step.block === "check") return `${step.who === "manager" ? "A manager" : "HR"} checks: ${step.text}`;
  return `Sends ${messageTo ?? "them"} this message: ${step.text}`;
}

function asStep(added: AddedStep, messageTo: string | null): DraftStep {
  return {
    id: added.id,
    title: BLOCK_TITLES[added.block],
    does: describeAdded(added, messageTo),
    agent: added.block === "wait" ? "tempo" : added.block === "message" ? "dispatch" : null,
    role: added.block === "check" ? added.who : null,
    needs: [added.after],
    sees: [],
    not_shown: [],
    passes_on: [],
    remind_after_hours: [],
    escalate_after_hours: null,
    can_remind: false,
    can_remove: true,
    locked_because: null,
    used_by: [],
    added_by_hr: true,
    isNew: true,
    isRemoved: false,
  };
}

/** The steps as they would be, with removed ones kept and marked so they can be put back. */
export function withChanges(live: WorkflowStep[], changes: WorkflowChanges, messageTo: string | null): DraftStep[] {
  let steps: DraftStep[] = live.map((step) => {
    const setting = changes.settings[step.id];
    return {
      ...step,
      remind_after_hours: setting?.remind_after_hours ?? step.remind_after_hours,
      escalate_after_hours: setting?.escalate_after_hours ?? step.escalate_after_hours,
      isNew: false,
      isRemoved: changes.removed.includes(step.id),
    };
  });
  for (const added of changes.added) {
    steps = steps.flatMap((step) => {
      const moved = step.needs.includes(added.after)
        ? { ...step, needs: step.needs.map((need) => (need === added.after ? added.id : need)) }
        : step;
      return step.id === added.after ? [moved, asStep(added, messageTo)] : [moved];
    });
  }
  return steps;
}

/** The steps once the removed ones are gone: what followed them follows what they followed. */
export function withoutRemoved(steps: DraftStep[]): DraftStep[] {
  return steps
    .filter((step) => step.isRemoved)
    .reduce(
      (rest, gone) => {
        const needs = rest.find((step) => step.id === gone.id)?.needs ?? [];
        return rest
          .filter((step) => step.id !== gone.id)
          .map((step) => ({
            ...step,
            needs: [...new Set(step.needs.flatMap((need) => (need === gone.id ? needs : [need])))],
          }));
      },
      steps,
    );
}

/** Later steps, still in the draft, that use what this step passes on. They have to go first. */
export function stillUsing(steps: DraftStep[], step: DraftStep): DraftStep[] {
  return steps.filter((row) => step.used_by.includes(row.id) && !row.isRemoved);
}

/** Rows for the picture: a step sits one row below the lowest step it needs. */
export function rowsOf<T extends { id: string; needs: string[] }>(steps: T[]): T[][] {
  const byId = new Map(steps.map((step) => [step.id, step]));
  const depths = new Map<string, number>();
  const depth = (id: string): number => {
    const known = depths.get(id);
    if (known !== undefined) return known;
    depths.set(id, 0); // a loop cannot be stored, but never hang on one
    const needs = (byId.get(id)?.needs ?? []).filter((need) => byId.has(need));
    const value = needs.length ? Math.max(...needs.map(depth)) + 1 : 0;
    depths.set(id, value);
    return value;
  };
  const rows: T[][] = [];
  for (const step of steps) (rows[depth(step.id)] ??= []).push(step);
  return rows;
}

export function changeCount(changes: WorkflowChanges): number {
  return Object.keys(changes.settings).length + changes.removed.length + changes.added.length;
}

/** Undo everything that hangs off an added step along with it, so nothing points at a missing step. */
export function withoutAdded(changes: WorkflowChanges, id: string): WorkflowChanges {
  const gone = changes.added.find((step) => step.id === id);
  if (!gone) return changes;
  return {
    ...changes,
    added: changes.added
      .filter((step) => step.id !== id)
      .map((step) => (step.after === id ? { ...step, after: gone.after } : step)),
  };
}
