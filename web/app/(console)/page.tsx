"use client";

import Link from "next/link";

import { Avatar, Badge, Card, ErrorState, LoadingState, PageHeader, buttonVariants } from "@/components/ui";
import { MyHome, OwnerHome } from "@/components/role-homes";
import { DueSoon, WorkBoxes } from "@/components/work-boxes";
import { ApiError } from "@/lib/api";
import { groupByArea } from "@/lib/areas";
import { useAuth } from "@/lib/auth";
import { humanize, splitSubject } from "@/lib/format";
import { isOpen } from "@/lib/hiring";
import type { Applicant, RunSummary } from "@/lib/types";
import { useNow } from "@/lib/use-now";
import { useSubjects } from "@/lib/use-subjects";
import { useTasks } from "@/lib/use-tasks";
import { holderOf } from "@/lib/work";

const CAN_HIRE = ["hr_admin", "hr_ops"];
const NUMBER_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];
const inWords = (count: number) => NUMBER_WORDS[count] ?? String(count);

const isForbidden = (error: unknown) => error instanceof ApiError && error.status === 403;

const STOPPED_SHOWN = 3;

/** Work that stopped. It has no task, so without this it would only show on the Runs page. */
function Stopped({ runs }: { runs: RunSummary[] }) {
  if (runs.length === 0) return null;
  return (
    <section aria-labelledby="stopped">
      <h2 id="stopped" className="mb-2.5 font-semibold">Stopped, needs a look</h2>
      <Card className="overflow-hidden">
        <ul className="divide-y divide-border">
          {runs.slice(0, STOPPED_SHOWN).map((run) => {
            const { name } = splitSubject(run.subject_label);
            return (
              <li key={run.id}>
                <Link href={`/runs/${run.id}`} className="flex items-center gap-3 px-5 py-3.5 hover:bg-muted">
                  <Avatar name={name} />
                  <span className="min-w-0 flex-1 leading-snug">
                    <span className="block font-semibold">{name}</span>
                    <span className="block text-sm text-muted-foreground">{humanize(run.definition_name)}</span>
                  </span>
                  <Badge tone={run.status === "failed" ? "bad" : "warn"}>{humanize(run.status)}</Badge>
                </Link>
              </li>
            );
          })}
        </ul>
      </Card>
      {runs.length > STOPPED_SHOWN && (
        <Link href="/runs" className="mt-2 inline-block text-sm font-semibold underline underline-offset-4">
          See all {runs.length}
        </Link>
      )}
    </section>
  );
}

/** Everything that is moving without the reader, in one line. Each number opens its page. */
function Elsewhere({ runs, applicants, withOthers, othersHref }: {
  runs: RunSummary[];
  applicants?: Applicant[];
  withOthers: number;
  othersHref: string;
}) {
  const underWay = (name: string) =>
    runs.filter((run) => run.definition_name === name && run.status !== "completed" && run.status !== "cancelled").length;
  const facts: [number, string, string][] = [
    [applicants?.filter((person) => isOpen(person.stage)).length ?? 0, "being considered", "/hiring"],
    [underWay("onboarding"), "joining", "/runs?workflow=onboarding"],
    [underWay("exit"), "leaving", "/runs?workflow=exit"],
    [withOthers, "waiting on other people", othersHref],
  ];
  const shown = facts.filter(([count]) => count > 0);
  if (shown.length === 0) return null;
  return (
    <ul aria-label="Everything else" className="flex flex-wrap gap-x-6 gap-y-2 border-t border-border pt-5 text-sm text-muted-foreground">
      {shown.map(([count, label, href]) => (
        <li key={label}>
          <Link href={href} className="hover:text-foreground hover:underline hover:underline-offset-4 pointer-coarse:py-2">
            <span className="font-semibold text-foreground">{count}</span> {label}
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function HomePage() {
  const { session } = useAuth();
  const roles = session?.user.roles ?? [];
  if (roles.length === 1 && roles[0] === "owner") return <OwnerHome />;
  if (roles.length === 1 && ["new_joiner", "employee"].includes(roles[0])) return <MyHome />;
  return <WorkHome />;
}

function WorkHome() {
  const { hasRole } = useAuth();
  const now = useNow();
  const { query: tasks, all, mine, others, roles } = useTasks();
  const { runs, applicants, subjectOf, taskArea } = useSubjects();

  if (tasks.isPending || runs.isPending) {
    return (
      <>
        <PageHeader title="Home" />
        <LoadingState label="Loading your work" rows={5} />
      </>
    );
  }

  const list = runs.data ?? [];
  // The API lists only the reader's own tasks, so other waits come from the runs.
  const waiting = list.filter((run) => holderOf(run, all, roles).kind === "waiting");
  const stopped = list.filter((run) => run.status === "failed" || run.status === "paused");
  // Not every role may read tasks or runs. That is a smaller page, not a broken one.
  const failure = [tasks, runs].find((query) => query.isError && !isForbidden(query.error));

  const title = tasks.isError
    ? "Work under way"
    : mine.length === 0
      ? "Nothing needs you right now"
      : `${inWords(mine.length)} ${mine.length === 1 ? "decision needs" : "decisions need"} you`;

  return (
    <>
      <PageHeader
        title={title}
        actions={
          hasRole(...CAN_HIRE) && (
            <Link href="/hires?add=1" className={buttonVariants({ variant: mine.length > 0 ? "secondary" : "primary" })}>
              Add a new hire
            </Link>
          )
        }
      />
      <div className="space-y-9">
        <DueSoon tasks={mine} subjectOf={subjectOf} now={now} />
        {mine.length > 0 && <WorkBoxes areas={groupByArea(mine, [], taskArea)} subjectOf={subjectOf} now={now} />}
        <Stopped runs={stopped} />
        {failure && <ErrorState error={failure.error} onRetry={() => failure.refetch()} />}
        <Elsewhere
          runs={list}
          applicants={applicants}
          withOthers={others.length + waiting.length}
          othersHref={others.length > 0 ? "/inbox" : "/runs"}
        />
      </div>
    </>
  );
}
