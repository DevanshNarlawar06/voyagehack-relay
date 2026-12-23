"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Applicant, HumanTask } from "@/lib/types";

/** Everyone who applied, and a way to find who a task is about. Empty for roles outside hiring. */
export function useApplicants() {
  const { hasRole } = useAuth();
  const query = useQuery({
    queryKey: ["applicants", undefined],
    queryFn: () => api.applicants(),
    enabled: hasRole("hr_admin", "hr_ops", "manager"),
    refetchInterval: 15_000,
    retry: false,
  });
  const applicantOf = (task: HumanTask): Applicant | undefined =>
    task.action.startsWith("hiring.") ? query.data?.find((row) => row.run_id !== null && row.run_id === task.run_id) : undefined;
  return { applicants: query.data, applicantOf };
}
