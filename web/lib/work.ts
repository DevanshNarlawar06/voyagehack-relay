// Who holds each piece of work: Relay, you, or someone else. Derived from runs and open tasks.
import { humanize, roleLabel } from "@/lib/format";
import type { HumanTask, RunSummary } from "@/lib/types";

export type HolderKind = "relay" | "you" | "person" | "waiting" | "paused" | "failed" | "done" | "cancelled";

export interface Holder {
  kind: HolderKind;
  label: string;
}

/** Soonest deadline first; tasks without one go last. */
export function byDeadline(a: HumanTask, b: HumanTask): number {
  const at = a.sla_due_at ? new Date(a.sla_due_at).getTime() : Infinity;
  const bt = b.sla_due_at ? new Date(b.sla_due_at).getTime() : Infinity;
  return at === bt ? 0 : at - bt;
}

/** Split open tasks into the ones this person can decide and the rest. */
export function splitTasks(tasks: HumanTask[], roles: string[]): { mine: HumanTask[]; others: HumanTask[] } {
  const sorted = [...tasks].sort(byDeadline);
  return {
    mine: sorted.filter((task) => roles.includes(task.assignee_role)),
    others: sorted.filter((task) => !roles.includes(task.assignee_role)),
  };
}

/**
 * Who has a run now. The API returns only the reader's own tasks, so a waiting run with no visible
 * task says "Waiting" rather than guessing at a person.
 */
export function holderOf(run: RunSummary, tasks: HumanTask[], roles: string[]): Holder {
  if (run.status === "completed") return { kind: "done", label: "Done" };
  if (run.status === "cancelled") return { kind: "cancelled", label: "Cancelled" };
  if (run.status === "failed") return { kind: "failed", label: "Failed" };
  if (run.status === "paused") return { kind: "paused", label: "Paused" };
  const open = tasks.filter((task) => task.run_id === run.id);
  if (open.some((task) => roles.includes(task.assignee_role))) return { kind: "you", label: "You" };
  if (open.length > 0) return { kind: "person", label: roleLabel(open[0].assignee_role) };
  if (run.status === "waiting") return { kind: "waiting", label: "Waiting" };
  return { kind: "relay", label: "Relay" };
}

/** What a run is doing, in a few words: its open task if there is one, else its workflow. */
export function currentWork(run: RunSummary, tasks: HumanTask[]): string {
  return tasks.find((task) => task.run_id === run.id)?.title ?? humanize(run.definition_name);
}

/** Two facts about the same thing from different places, such as "Name on offer" and "Name on PAN". */
export function findComparison(
  facts: Record<string, string>,
): { sides: [{ label: string; value: string }, { label: string; value: string }]; rest: [string, string][] } | null {
  const entries = Object.entries(facts);
  for (const [first, a] of entries) {
    const subject = /^(.+) on (.+)$/.exec(first);
    if (!subject) continue;
    const match = entries.find(([label]) => label !== first && label.startsWith(`${subject[1]} on `));
    if (!match || match[1] === a) continue;
    return {
      sides: [
        { label: first, value: a },
        { label: match[0], value: match[1] },
      ],
      rest: entries.filter(([label]) => label !== first && label !== match[0]),
    };
  }
  return null;
}

/** Break a value into words, marking the ones the other value does not have. */
export function markDifferences(value: string, other: string): { word: string; differs: boolean }[] {
  const known = new Set(other.toLowerCase().split(/\s+/));
  return value.split(/\s+/).map((word) => ({ word, differs: !known.has(word.toLowerCase()) }));
}
