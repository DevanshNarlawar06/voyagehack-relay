// Sorts open work into the few areas HR thinks in, so a screen can show a box per area, not every task.
import { humanize } from "@/lib/format";
import type { HumanTask, RunSummary } from "@/lib/types";

export interface Area {
  id: string;
  label: string;
}

const HIRING: Area = { id: "hiring", label: "Hiring" };
const ONBOARDING: Area = { id: "onboarding", label: "Onboarding" };
const LEAVING: Area = { id: "leaving", label: "Leaving" };
const OTHER: Area = { id: "other", label: "Other" };

const BY_WORKFLOW: Record<string, Area> = {
  hiring: HIRING,
  onboarding: ONBOARDING,
  onboarding_probation: ONBOARDING,
  exit: LEAVING,
  asset_recovery: LEAVING,
};

// For a reader who may see a task but not its run.
const BY_ACTION: [RegExp, Area][] = [
  [/^hiring\./, HIRING],
  [/^employment\.resignation\./, LEAVING],
  [/^(employee|assets|employment\.probation)\./, ONBOARDING],
];

const ORDER = [HIRING.id, ONBOARDING.id, LEAVING.id];

/** The area a task belongs to. A workflow added later gets a box of its own, under its own name. */
export function areaOf(task: HumanTask, run?: RunSummary): Area {
  if (run) return BY_WORKFLOW[run.definition_name] ?? { id: run.definition_name, label: humanize(run.definition_name) };
  return BY_ACTION.find(([pattern]) => pattern.test(task.action))?.[1] ?? OTHER;
}

export interface AreaWork extends Area {
  mine: HumanTask[];
  others: HumanTask[];
}

/** One entry per area with open work, in the order people meet them. */
export function groupByArea(mine: HumanTask[], others: HumanTask[], area: (task: HumanTask) => Area): AreaWork[] {
  const groups = new Map<string, AreaWork>();
  const add = (task: HumanTask, side: "mine" | "others") => {
    const found = area(task);
    const group = groups.get(found.id) ?? { ...found, mine: [], others: [] };
    group[side].push(task);
    groups.set(found.id, group);
  };
  mine.forEach((task) => add(task, "mine"));
  others.forEach((task) => add(task, "others"));
  const place = (id: string) => (ORDER.includes(id) ? ORDER.indexOf(id) : ORDER.length);
  return [...groups.values()].sort((a, b) => place(a.id) - place(b.id) || a.label.localeCompare(b.label));
}

// Said once above a group, instead of on every row in it.
const GROUP_TITLES: Record<string, string> = {
  "hiring.candidate.shortlist_decision": "Choose who to meet",
  "hiring.interview.record": "Add interview notes",
};

/** What a task asks for, in the words of the workflow. */
export const askOf = (task: HumanTask) => GROUP_TITLES[task.action] ?? task.title;

export interface TaskGroup {
  title: string;
  tasks: HumanTask[];
}

/** Tasks that ask for the same thing, together. Keeps the order the tasks came in. */
export function groupByAsk(tasks: HumanTask[]): TaskGroup[] {
  const groups = new Map<string, HumanTask[]>();
  tasks.forEach((task) => {
    const title = askOf(task);
    groups.set(title, [...(groups.get(title) ?? []), task]);
  });
  return [...groups].map(([title, members]) => ({ title, tasks: members }));
}

const SOON_MS = 24 * 60 * 60 * 1000;

/** Overdue, or due within a day. */
export const isDueSoon = (task: HumanTask, now: number) =>
  task.sla_due_at !== null && new Date(task.sla_due_at).getTime() - now <= SOON_MS;
