import Link from "next/link";

import { Avatar, Card } from "@/components/ui";
import { HolderBadge, ProgressTrack } from "@/components/work";
import { cn, dateTime, humanize, inr, splitSubject } from "@/lib/format";
import type { HumanTask, RunSummary } from "@/lib/types";
import { currentWork, holderOf } from "@/lib/work";

const HEAD = "px-5 py-2.5 text-left text-[13px] font-normal whitespace-nowrap text-muted-foreground";
const CELL = "border-t border-border px-5 py-3";

/** Runs as people, what is happening, how far along and who has it. Folds into one column on phones. */
export function RunTable({
  runs,
  tasks,
  roles,
  caption,
  full = false,
}: {
  runs: RunSummary[];
  tasks: HumanTask[];
  roles: string[];
  caption: string;
  /** Adds when each run started and what it cost. */
  full?: boolean;
}) {
  return (
    <Card className="overflow-hidden">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="max-md:sr-only">
          <tr>
            <th scope="col" className={HEAD}>Person</th>
            <th scope="col" className={cn(HEAD, "hidden md:table-cell")}>Now</th>
            <th scope="col" className={cn(HEAD, "hidden md:table-cell", full ? "w-[24%]" : "w-[30%]")}>Progress</th>
            <th scope="col" className={cn(HEAD, "hidden md:table-cell")}>Who has it</th>
            {full && <th scope="col" className={cn(HEAD, "hidden xl:table-cell")}>Started</th>}
            {full && <th scope="col" className={cn(HEAD, "hidden text-right lg:table-cell")}>Cost</th>}
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => {
            const holder = holderOf(run, tasks, roles);
            const { name, role } = splitSubject(run.subject_label);
            const workflow = humanize(run.definition_name);
            const work = currentWork(run, tasks);
            return (
              <tr key={run.id} className="relative hover:bg-muted/60">
                <th scope="row" className={cn(CELL, "text-left font-normal")}>
                  <div className="flex items-center gap-3">
                    <Avatar name={name} turn={holder.kind === "you"} />
                    <div className="min-w-0 flex-1 leading-snug md:whitespace-nowrap">
                      <Link href={`/runs/${run.id}`} className="font-semibold after:absolute after:inset-0">
                        {name}
                      </Link>
                      {role && <p className="text-[13px] text-muted-foreground">{role}</p>}
                      <p className="text-[13px] text-muted-foreground md:hidden">{work}</p>
                    </div>
                    <span className="md:hidden">
                      <HolderBadge holder={holder} />
                    </span>
                  </div>
                  <ProgressTrack done={run.steps_done} total={run.steps_total} holder={holder.kind} className="mt-2 md:hidden" />
                </th>
                <td className={cn(CELL, "hidden leading-snug md:table-cell")}>
                  {work}
                  {(work !== workflow || run.parent_run_id) && (
                    <p className="text-[13px] text-muted-foreground">
                      {[work !== workflow && workflow, run.parent_run_id && "linked run"].filter(Boolean).join(", ")}
                    </p>
                  )}
                </td>
                <td className={cn(CELL, "hidden md:table-cell")}>
                  <ProgressTrack done={run.steps_done} total={run.steps_total} holder={holder.kind} />
                </td>
                <td className={cn(CELL, "hidden md:table-cell")}>
                  <HolderBadge holder={holder} />
                </td>
                {full && <td className={cn(CELL, "hidden whitespace-nowrap text-muted-foreground xl:table-cell")}>{dateTime(run.started_at)}</td>}
                {full && <td className={cn(CELL, "hidden text-right tabular-nums lg:table-cell")}>{inr(run.cost_inr)}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}
