"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { RunTable } from "@/components/run-table";
import { Button, EmptyState, ErrorState, LoadingState, PageHeader, inputStyles } from "@/components/ui";
import { api } from "@/lib/api";
import { cn, humanize } from "@/lib/format";
import type { RunStatus } from "@/lib/types";
import { useTasks } from "@/lib/use-tasks";

const FILTERS: RunStatus[] = ["running", "waiting", "paused", "completed", "failed", "cancelled"];
const WORKFLOWS = ["hiring", "onboarding", "onboarding_probation", "exit"];

function href(status?: string, workflow?: string): string {
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (workflow) query.set("workflow", workflow);
  const qs = query.toString();
  return qs ? `/runs?${qs}` : "/runs";
}

function RunsContent() {
  const params = useSearchParams();
  const router = useRouter();
  const { all: tasks, roles } = useTasks();
  const raw = params.get("status");
  const status = FILTERS.find((f) => f === raw);
  const workflow = WORKFLOWS.find((w) => w === params.get("workflow"));
  const runs = useQuery({
    queryKey: ["runs", status, workflow],
    queryFn: () => api.runs(status, workflow),
    refetchInterval: 3_000,
  });

  return (
    <>
      <PageHeader title="Runs" description="Everyone Relay is working for, newest first." />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="-mx-4 flex gap-1 overflow-x-auto px-4 py-1 sm:mx-0 sm:flex-wrap sm:px-0" role="group" aria-label="Filter by status">
          {[undefined, ...FILTERS].map((filter) => (
            <Button
              key={filter ?? "all"}
              size="sm"
              variant="ghost"
              aria-pressed={status === filter}
              className={cn(status === filter && "bg-accent-tint text-accent hover:bg-accent-tint hover:text-accent")}
              onClick={() => router.push(href(filter, workflow))}
            >
              {filter ? humanize(filter) : "All"}
            </Button>
          ))}
        </div>
        <select
          aria-label="Workflow"
          value={workflow ?? ""}
          onChange={(event) => router.push(href(status, event.target.value || undefined))}
          className={cn(inputStyles, "h-9 px-3")}
        >
          <option value="">All workflows</option>
          {WORKFLOWS.map((name) => (
            <option key={name} value={name}>
              {humanize(name)}
            </option>
          ))}
        </select>
      </div>
      {runs.isPending && <LoadingState label="Loading runs" />}
      {runs.isError && <ErrorState error={runs.error} onRetry={() => runs.refetch()} />}
      {runs.data?.length === 0 && (
        <EmptyState
          title={status || workflow ? "No runs match these filters" : "No runs yet"}
          description={status || workflow ? "Try another filter." : "A run starts when a candidate accepts an approved offer."}
        />
      )}
      {runs.data && runs.data.length > 0 && (
        <RunTable runs={runs.data} tasks={tasks} roles={roles} caption="Runs" full />
      )}
    </>
  );
}

export default function RunsPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading runs" />}>
      <RunsContent />
    </Suspense>
  );
}
