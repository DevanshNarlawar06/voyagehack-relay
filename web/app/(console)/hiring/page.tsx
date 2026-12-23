"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { NewApplicantForm, NewJobForm } from "@/components/hiring-forms";
import { Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, humanize } from "@/lib/format";
import { STAGES } from "@/lib/hiring";
import type { Applicant, Job } from "@/lib/types";
import { useHideNames } from "@/lib/use-hide-names";

const EARLY = ["reading", "shortlist"];
const day = (stamp: string) => new Date(stamp).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** Best match first. People who are out go last; people without a score come after those with one. */
function byMatch(a: Applicant, b: Applicant): number {
  const out = Number(a.stage === "declined") - Number(b.stage === "declined");
  return out || (b.score ?? -1) - (a.score ?? -1) || a.name.localeCompare(b.name);
}

function Needs({ job }: { job: Job }) {
  return (
    <Card className="mb-5 p-5">
      <h2 className="font-semibold">What {job.title} needs</h2>
      <p className="mt-1 text-sm text-muted-foreground">Folio reads each resume without seeing this list. Only Gauge compares against it.</p>
      <ul className="mt-3 divide-y divide-border text-[15px]">
        {job.requirements.map((need) => (
          <li key={need.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
            {need.text}
            <span className="flex items-center gap-2 text-sm text-muted-foreground">
              {need.must_have && <Badge>Must have</Badge>}
              {humanize(need.importance)} importance
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function PeopleTable({ people, hideNames }: { people: Applicant[]; hideNames: boolean }) {
  const cell = "border-t border-border px-4 py-3 md:px-5";
  const head = "px-4 py-2.5 text-left text-[13px] font-normal text-muted-foreground md:px-5";
  return (
    <Card className="overflow-hidden">
      <table className="w-full text-[15px]">
        <caption className="sr-only">Applicants, best match first</caption>
        <thead>
          <tr>
            <th scope="col" className={cn(head, "w-20")}>Score</th>
            <th scope="col" className={head}>Person</th>
            <th scope="col" className={head}>Now</th>
            <th scope="col" className={cn(head, "max-md:hidden")}>Applied</th>
          </tr>
        </thead>
        <tbody>
          {people.map((person, index) => (
            <tr key={person.ref} className={cn("relative hover:bg-muted/60", person.stage === "declined" && "text-muted-foreground")}>
              <td className={cn(cell, "font-serif text-[28px] leading-none")}>
                {person.score ?? <span className="font-sans text-sm text-muted-foreground">Not yet</span>}
              </td>
              <th scope="row" className={cn(cell, "text-left font-normal")}>
                <Link href={`/hiring/${person.ref}`} className="font-semibold after:absolute after:inset-0">
                  {hideNames && EARLY.includes(person.stage) ? `Applicant ${index + 1}` : person.name}
                </Link>
                {person.not_shown.length > 0 && (
                  <span className="block text-[13px] text-muted-foreground">Not shown in the resume: {person.not_shown.join(", ")}</span>
                )}
              </th>
              <td className={cell}>
                <Badge tone={STAGES[person.stage].tone}>{STAGES[person.stage].label}</Badge>
              </td>
              <td className={cn(cell, "text-sm whitespace-nowrap text-muted-foreground max-md:hidden")}>{day(person.applied_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function HiringContent() {
  const router = useRouter();
  const { hasRole } = useAuth();
  const isHr = hasRole("hr_admin", "hr_ops");
  const wanted = useSearchParams().get("job");
  const [panel, setPanel] = useState<"job" | "person" | "needs" | null>(null);
  const [hideNames, setHideNames] = useHideNames();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.jobs(), refetchInterval: 5_000 });
  const job = jobs.data?.find((row) => row.ref === wanted) ?? jobs.data?.[0];
  const people = useQuery({
    queryKey: ["applicants", job?.ref],
    queryFn: () => api.applicants(job?.ref),
    enabled: Boolean(job),
    refetchInterval: 5_000,
  });
  const close = () => setPanel(null);

  return (
    <>
      <PageHeader
        title="Hiring"
        description="Everyone who applied, best match first. Open a person to see how the score was made. The score is a suggestion: people decide."
        actions={
          isHr && (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setPanel("job")}>New job</Button>
              {job && (
                <Button variant="primary" onClick={() => setPanel("person")}>
                  Add an applicant
                </Button>
              )}
            </div>
          )
        }
      />
      {panel === "job" && (
        <NewJobForm
          onDone={(ref) => {
            close();
            if (ref) router.push(`/hiring?job=${ref}`);
          }}
        />
      )}
      {panel === "person" && job && <NewApplicantForm key={job.ref} job={job} onDone={close} />}
      {jobs.isPending && <LoadingState label="Loading jobs" />}
      {jobs.isError && <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} />}
      {jobs.data?.length === 0 && (
        <EmptyState title="No open jobs" description={isHr ? "Open a job, say what it needs, then add the people who applied." : "Jobs you are hiring for appear here."} />
      )}
      {jobs.data && job && (
        <>
          <nav aria-label="Jobs" className="mb-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-border [scrollbar-width:none]">
            {jobs.data.map((row) => (
              <Link
                key={row.ref}
                href={`/hiring?job=${row.ref}`}
                aria-current={row.ref === job.ref ? "page" : undefined}
                className={cn(
                  "border-b-2 px-3.5 py-2.5 whitespace-nowrap",
                  row.ref === job.ref ? "border-accent font-semibold" : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {row.title} {row.applicants}
              </Link>
            ))}
          </nav>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              {job.department}, {job.location}. {job.manager_name} makes the final choice.
            </p>
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={hideNames} onChange={(event) => setHideNames(event.target.checked)} className="size-4 accent-accent" />
                Hide names until shortlisted
              </label>
              <Button size="sm" aria-expanded={panel === "needs"} onClick={() => setPanel(panel === "needs" ? null : "needs")}>
                What this job needs
              </Button>
            </div>
          </div>
          {panel === "needs" && <Needs job={job} />}
          {people.isPending && <LoadingState label="Loading applicants" />}
          {people.isError && <ErrorState error={people.error} onRetry={() => people.refetch()} />}
          {people.data?.length === 0 && <EmptyState title="Nobody has applied yet" description="Applicants appear here as soon as they are added." />}
          {people.data && people.data.length > 0 && <PeopleTable people={[...people.data].sort(byMatch)} hideNames={hideNames} />}
        </>
      )}
    </>
  );
}

export default function HiringPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading jobs" />}>
      <HiringContent />
    </Suspense>
  );
}
