// Open work as a few closed boxes, one per area. Hovering gives a short look inside; opening shows the people.
import { BriefcaseBusiness, DoorOpen, Folder, UserPlus, type LucideIcon } from "lucide-react";
import Link from "next/link";

import { Avatar, Card } from "@/components/ui";
import { DueBadge } from "@/components/work";
import { groupByAsk, isDueSoon, type AreaWork } from "@/lib/areas";
import { cn, slaLabel } from "@/lib/format";
import type { HumanTask } from "@/lib/types";
import type { Subject } from "@/lib/use-subjects";

const ICONS: Record<string, LucideIcon> = { hiring: BriefcaseBusiness, onboarding: UserPlus, leaving: DoorOpen };

const NAMED = 2;
const ASKS = 2;

/** "Rhea Thomas, Nikhil Verma and 4 more". */
function nameList(names: string[]): string {
  const rest = names.length - NAMED;
  return rest > 0 ? `${names.slice(0, NAMED).join(", ")} and ${rest} more` : names.join(" and ");
}

/** The one thing worth knowing about a closed box. */
function restingLine({ mine, others }: AreaWork, now: number): { text: string; urgent: boolean } {
  const next = mine.find((task) => task.sla_due_at);
  if (next) {
    const sla = slaLabel(next.sla_due_at, now);
    return { text: mine.length > 1 ? `Next: ${sla.text.toLowerCase()}` : sla.text, urgent: sla.overdue };
  }
  if (mine.length > 0) return { text: "No deadline", urgent: false };
  return { text: `${others.length} with other people`, urgent: false };
}

function WorkBox({ work, subjectOf, now }: { work: AreaWork; subjectOf: (task: HumanTask) => Subject; now: number }) {
  const Icon = ICONS[work.id] ?? Folder;
  const count = work.mine.length;
  const resting = restingLine(work, now);
  const asks = groupByAsk(count > 0 ? work.mine : work.others);
  const unseen = asks.slice(ASKS).reduce((sum, ask) => sum + ask.tasks.length, 0);
  const layer = "col-start-1 row-start-1 transition duration-200 ease-out";
  return (
    <Link
      href={`/inbox?box=${encodeURIComponent(work.id)}`}
      className={cn(
        "group flex h-full flex-col rounded-xl border border-border bg-surface p-5 transition-colors duration-200 hover:border-accent/60 focus-visible:border-accent/60",
        count === 0 && "text-muted-foreground",
      )}
    >
      <span className="flex items-center gap-2.5 font-semibold">
        <Icon className="size-[18px] text-muted-foreground" strokeWidth={1.7} aria-hidden />
        {work.label}
      </span>
      <span className="mt-3 flex items-baseline gap-2">
        <span className="font-serif text-[44px] leading-none">{count}</span>
        <span className="text-sm text-muted-foreground">for you</span>
      </span>
      {/* Both share one cell, so the box never changes size when it swaps them. Touch screens have no hover and skip the look inside. */}
      <span className="mt-4 grid flex-1 text-[13px] leading-snug">
        <span
          className={cn(
            layer,
            "self-end text-muted-foreground group-hover:-translate-y-1 group-hover:opacity-0 group-focus-visible:-translate-y-1 group-focus-visible:opacity-0",
            resting.urgent && "font-semibold text-danger",
          )}
        >
          {resting.text}
        </span>
        <span
          data-peek
          className={cn(
            layer,
            "min-w-0 translate-y-1.5 space-y-1.5 [@media(hover:none)]:hidden self-end opacity-0 group-hover:translate-y-0 group-hover:opacity-100 group-hover:delay-75 group-focus-visible:translate-y-0 group-focus-visible:opacity-100",
          )}
        >
          {asks.slice(0, ASKS).map(({ title, tasks }) => (
            <span key={title} className="block">
              <span className="block truncate font-semibold text-foreground">{title}</span>
              <span className="block truncate text-muted-foreground">
                {nameList(tasks.flatMap((task) => subjectOf(task).name ?? [])) || `${tasks.length} waiting`}
              </span>
            </span>
          ))}
          {unseen > 0 && <span className="block text-muted-foreground">{unseen} more inside</span>}
        </span>
      </span>
    </Link>
  );
}

/** One box per area. */
export function WorkBoxes({ areas, subjectOf, now }: { areas: AreaWork[]; subjectOf: (task: HumanTask) => Subject; now: number }) {
  return (
    <ul aria-label="Work by area" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {areas.map((work) => (
        <li key={work.id} className="min-w-0">
          <WorkBox work={work} subjectOf={subjectOf} now={now} />
        </li>
      ))}
    </ul>
  );
}

const SOON_SHOWN = 3;

/** Deadlines within a day, so a closed box never hides one. Shows nothing when there are none. */
export function DueSoon({ tasks, subjectOf, now }: { tasks: HumanTask[]; subjectOf: (task: HumanTask) => Subject; now: number }) {
  const soon = tasks.filter((task) => isDueSoon(task, now));
  if (soon.length === 0) return null;
  const rest = soon.length - SOON_SHOWN;
  return (
    <section aria-labelledby="due-soon">
      <h2 id="due-soon" className="mb-2.5 font-semibold">Due soon</h2>
      <Card className="overflow-hidden">
        <ul className="divide-y divide-border">
          {soon.slice(0, SOON_SHOWN).map((task) => {
            const { name, href } = subjectOf(task);
            return (
              <li key={task.id}>
                <Link href={href} className="flex items-center gap-3 px-5 py-3.5 hover:bg-muted">
                  <Avatar name={name ?? task.title} turn />
                  <span className="min-w-0 flex-1 leading-snug">
                    <span className="block font-semibold">{name ?? task.title}</span>
                    {name && <span className="block text-sm text-muted-foreground">{task.title}</span>}
                  </span>
                  <DueBadge due={task.sla_due_at} now={now} mine />
                </Link>
              </li>
            );
          })}
        </ul>
      </Card>
      {rest > 0 && <p className="mt-2 text-sm text-muted-foreground">{rest} more due soon, in the boxes below.</p>}
    </section>
  );
}
