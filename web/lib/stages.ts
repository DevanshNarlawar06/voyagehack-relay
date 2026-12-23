// Turns a run's dependency graph into stages people can read: what happens in order, and what
// happens at the same time, grouped by the team it belongs to.
import type { Step } from "@/lib/types";

export interface Lane {
  team: string;
  steps: Step[];
}

export interface Stage {
  title: string;
  parallel: boolean;
  steps: Step[];
  /** Only a parallel stage is split by team. */
  lanes: Lane[];
}

const TEAMS: [RegExp, string][] = [
  [/^(directory|assets)\./, "IT"],
  [/^access\./, "Admin"],
  [/^(payroll|statutory)\./, "Finance"],
  [/^(comms|employee\.buddy)\./, "Manager and team"],
];

const TITLES: Record<string, string[]> = {
  onboarding: ["Offer and documents", "Set up, all at once", "Day one"],
};

export function teamOf(step: Step): string {
  return TEAMS.find(([pattern]) => pattern.test(step.action ?? ""))?.[1] ?? "HR";
}

/** How many steps must finish before each one, along the longest path. */
function depths(steps: Step[]): Map<string, number> {
  const byId = new Map(steps.map((step) => [step.step_id, step]));
  const known = new Map<string, number>();
  const visit = (id: string, seen: Set<string>): number => {
    const found = known.get(id);
    if (found !== undefined) return found;
    if (seen.has(id)) return 0; // the registry rejects cycles; never hang the page on one
    seen.add(id);
    const needs = byId.get(id)?.needs.filter((need) => byId.has(need)) ?? [];
    const depth = needs.length ? 1 + Math.max(...needs.map((need) => visit(need, seen))) : 0;
    known.set(id, depth);
    return depth;
  };
  steps.forEach((step) => visit(step.step_id, new Set()));
  return known;
}

function lanesOf(steps: Step[]): Lane[] {
  const lanes = new Map<string, Step[]>();
  steps.forEach((step) => lanes.set(teamOf(step), [...(lanes.get(teamOf(step)) ?? []), step]));
  return [...lanes].map(([team, members]) => ({ team, steps: members }));
}

/** Split a run into stages. Steps at the same depth run together; a chain of single steps runs in order. */
export function stagesOf(steps: Step[], workflow: string): Stage[] {
  const depth = depths(steps);
  const levels: Step[][] = [];
  steps.forEach((step) => (levels[depth.get(step.step_id) ?? 0] ??= []).push(step));

  const parts: { parallel: boolean; levels: Step[][] }[] = [];
  levels.forEach((level) => {
    const parallel = level.length > 1;
    const last = parts.at(-1);
    if (last && last.parallel === parallel) last.levels.push(level);
    else parts.push({ parallel, levels: [level] });
  });
  // One lone step between two parallel parts belongs with them, not in a column of its own.
  const merged: typeof parts = [];
  parts.forEach((part, index) => {
    const last = merged.at(-1);
    const bridge = !part.parallel && part.levels.length === 1 && last?.parallel && parts[index + 1]?.parallel;
    if (last?.parallel && (bridge || part.parallel)) last.levels.push(...part.levels);
    else merged.push({ parallel: part.parallel, levels: [...part.levels] });
  });

  const named = TITLES[workflow];
  return merged.map((part, index) => {
    const members = part.levels.flat();
    const fallback =
      merged.length === 1 ? "Steps" : part.parallel ? "At the same time" : index === 0 ? "First" : index === merged.length - 1 ? "To finish" : "Then";
    return {
      title: named?.length === merged.length ? named[index] : fallback,
      parallel: part.parallel,
      steps: members,
      lanes: part.parallel ? lanesOf(members) : [],
    };
  });
}
