"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { areaOf, type Area } from "@/lib/areas";
import { splitSubject } from "@/lib/format";
import type { Applicant, HumanTask, RunSummary } from "@/lib/types";
import { useApplicants } from "@/lib/use-applicants";
import { useHideNames } from "@/lib/use-hide-names";

export interface Subject {
  /** Who the task is about, when the reader may know. */
  name?: string;
  detail?: string;
  /** Where to act on it: the applicant's page, or the task in the inbox. */
  href: string;
  applicant?: Applicant;
  run?: RunSummary;
}

/** Who each open task is about, and which area it belongs to. */
export function useSubjects(refreshMs = 5_000) {
  // Names only. A role that may not read runs still gets its tasks.
  const runs = useQuery({
    queryKey: ["runs", undefined, undefined],
    queryFn: () => api.runs(),
    refetchInterval: ({ state }) => (state.status === "error" ? false : refreshMs),
  });
  const { applicants, applicantOf } = useApplicants();
  const [hideNames] = useHideNames();
  const runOf = (task: HumanTask) => runs.data?.find((run) => run.id === task.run_id);

  const subjectOf = (task: HumanTask): Subject => {
    const run = runOf(task);
    const applicant = applicantOf(task);
    if (applicant) {
      const hidden = hideNames && applicant.stage === "shortlist";
      return {
        name: hidden ? "Name hidden" : applicant.name,
        detail: applicant.job_title,
        href: `/hiring/${applicant.ref}`,
        applicant,
        run,
      };
    }
    // The task names its person even for a reader who may not open the run.
    const label = task.subject ?? run?.subject_label;
    const subject = label ? splitSubject(label) : undefined;
    return { name: subject?.name, detail: subject?.role ?? undefined, href: `/inbox?task=${task.id}`, run };
  };
  const taskArea = (task: HumanTask): Area => areaOf(task, runOf(task));
  return { runs, applicants, applicantOf, subjectOf, taskArea };
}
