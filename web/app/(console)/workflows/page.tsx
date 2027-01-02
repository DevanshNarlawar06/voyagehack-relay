"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";

import { Badge, Button, Card, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { WorkflowCanvas } from "@/components/workflow-canvas";
import { WorkflowStepPanel } from "@/components/workflow-step-panel";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, dateTime } from "@/lib/format";
import type { StepSettings, WorkflowChanges, WorkflowCheck, WorkflowDetail } from "@/lib/types";
import { NO_CHANGES, changeCount, withChanges, withoutAdded } from "@/lib/workflow-draft";

const ORDER = ["hiring", "onboarding", "onboarding_probation", "exit"];
const rank = (name: string) => (ORDER.includes(name) ? ORDER.indexOf(name) : ORDER.length);

function Versions({ flow, canActivate, onDone }: { flow: WorkflowDetail; canActivate: boolean; onDone: (message: string) => void }) {
  const [asking, setAsking] = useState<number | null>(null);
  const back = useMutation({
    mutationFn: (version: number) => api.rollbackWorkflow(flow.name, version),
    onSuccess: (row) => {
      setAsking(null);
      onDone(`${row.label} is live again.`);
    },
  });
  return (
    <details className="mt-6">
      <summary className="font-semibold">Versions</summary>
      <Card className="mt-3 divide-y divide-border">
        {flow.versions.map((row) => (
          <div key={row.version} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3 text-sm">
            <span className="font-semibold">{row.label}</span>
            {row.live && <Badge tone="good">Live</Badge>}
            <span className="text-muted-foreground">{dateTime(row.activated_at)}</span>
            {canActivate && !row.live && (
              <span className="ml-auto flex items-center gap-2">
                {asking === row.version ? (
                  <>
                    New people will use {row.label}.
                    <Button size="sm" variant="primary" disabled={back.isPending} onClick={() => back.mutate(row.version)}>Yes, go back</Button>
                    <Button size="sm" variant="ghost" onClick={() => setAsking(null)}>Cancel</Button>
                  </>
                ) : (
                  <Button size="sm" onClick={() => setAsking(row.version)}>Go back to this</Button>
                )}
              </span>
            )}
          </div>
        ))}
        {back.isError && <p role="alert" className="px-5 py-3 text-sm text-danger">{errorMessage(back.error)}</p>}
      </Card>
    </details>
  );
}

function Editor({ flow }: { flow: WorkflowDetail }) {
  const client = useQueryClient();
  const { hasRole } = useAuth();
  const canEdit = flow.editable && hasRole("hr_admin", "hr_ops");
  const canActivate = hasRole("hr_admin");
  const [changes, setChanges] = useState<WorkflowChanges>(flow.draft?.changes ?? NO_CHANGES);
  const [past, setPast] = useState<WorkflowChanges[]>([]);
  const [selected, setSelected] = useState<string | null>(flow.step_list[0]?.id ?? null);
  const [review, setReview] = useState<WorkflowCheck | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api.agents(), staleTime: Infinity });

  const save = useMutation({
    mutationFn: async (next: WorkflowChanges) => {
      if (changeCount(next)) return (await api.saveWorkflowDraft(flow.name, next)).problems;
      await api.discardWorkflowDraft(flow.name);
      return [];
    },
    scope: { id: `draft-${flow.name}` }, // saves run in the order they were made
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["workflow-editor", flow.name] });
    void client.invalidateQueries({ queryKey: ["workflow", flow.name] });
    void client.invalidateQueries({ queryKey: ["workflows"] });
  };
  const check = useMutation({
    mutationFn: async () => {
      await save.mutateAsync(changes);
      return api.checkWorkflow(flow.name);
    },
    onSuccess: (result) => {
      setReview(result);
      dialog.current?.showModal();
    },
  });
  const activate = useMutation({ mutationFn: () => api.activateWorkflow(flow.name) });

  const store = (next: WorkflowChanges) => {
    setChanges(next);
    setMessage(null);
    save.mutate(next);
  };
  const apply = (next: WorkflowChanges) => {
    setPast((rows) => [...rows.slice(-29), changes]);
    store(next);
  };
  const finish = (text: string) => {
    setChanges(NO_CHANGES);
    setPast([]);
    setMessage(text);
    refresh();
  };

  const steps = withChanges(flow.step_list, changes, flow.message_to);
  const step = steps.find((row) => row.id === selected) ?? steps[0];
  const count = changeCount(changes);
  const problems = count ? (save.data ?? flow.draft?.problems ?? []) : [];
  const error = [save, check].find((mutation) => mutation.isError)?.error;

  return (
    <>
      {message && (
        <p role="status" className="mb-4 flex items-center gap-2 rounded-lg bg-agent-tint px-4 py-3 text-sm font-semibold text-agent-ink">
          <CircleCheck className="size-[18px] shrink-0" aria-hidden /> {message}
        </p>
      )}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {flow.editable ? "Lime circles are people. Green logos are agents." : `This one cannot be edited here. ${flow.why_locked ?? ""}`}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm">{count ? `Draft, ${count} ${count === 1 ? "change" : "changes"}` : `Live, ${flow.version_label.toLowerCase()}`}</span>
          {canEdit && (
            <>
              <Button
                disabled={past.length === 0}
                onClick={() => {
                  store(past[past.length - 1]);
                  setPast(past.slice(0, -1));
                }}
              >
                Undo
              </Button>
              <Button variant="primary" disabled={count === 0 || check.isPending} onClick={() => check.mutate()}>Review changes</Button>
            </>
          )}
        </div>
      </div>
      {error && <p role="alert" className="mb-4 text-sm text-danger">{errorMessage(error)}</p>}
      {problems.length > 0 && (
        <div role="status" className="mb-4 rounded-lg bg-muted px-4 py-3 text-sm">
          <p className="font-semibold">Fix this before it can go live</p>
          <ul className="mt-1 space-y-1">{problems.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      )}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <WorkflowCanvas steps={steps} agents={agents.data ?? []} selected={step?.id ?? null} onSelect={setSelected} />
        {step && (
          <WorkflowStepPanel
            step={step}
            steps={steps}
            agents={agents.data ?? []}
            canEdit={canEdit}
            messageTo={flow.message_to}
            onSettings={(settings: StepSettings) =>
              apply({ ...changes, settings: { ...changes.settings, [step.id]: { ...changes.settings[step.id], ...settings } } })
            }
            onToggleRemoved={() => {
              if (step.isRemoved) return apply({ ...changes, removed: changes.removed.filter((id) => id !== step.id) });
              const settings = { ...changes.settings };
              delete settings[step.id];
              apply({ ...changes, settings, removed: [...changes.removed, step.id] });
            }}
            onAdd={(added) => {
              apply({ ...changes, added: [...changes.added, added] });
              setSelected(added.id);
            }}
            onDropAdded={() => {
              const after = changes.added.find((row) => row.id === step.id)?.after ?? null;
              apply(withoutAdded(changes, step.id));
              setSelected(after);
            }}
          />
        )}
      </div>
      <Versions flow={flow} canActivate={canActivate && flow.editable} onDone={finish} />
      <dialog
        ref={dialog}
        aria-labelledby="review-title"
        className="m-auto w-[min(560px,calc(100vw-2rem))] rounded-xl border border-border bg-surface p-6 text-foreground backdrop:bg-black/60"
      >
        <h2 id="review-title" className="text-lg font-semibold">What will change in {flow.label}</h2>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[15px]">{review?.summary.map((line) => <li key={line}>{line}</li>)}</ul>
        {review && review.problems.length > 0 ? (
          <>
            <h3 className="mt-5 font-semibold text-danger">Fix these first</h3>
            <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px]">{review.problems.map((line) => <li key={line}>{line}</li>)}</ul>
          </>
        ) : (
          <p className="mt-4 text-sm text-muted-foreground">
            Every decision that needs a person still has one. People already in progress finish on the version they started with.
          </p>
        )}
        {!canActivate && <p className="mt-4 text-sm font-semibold">Your draft is saved. An HR admin can make it live.</p>}
        {activate.isError && <p role="alert" className="mt-4 text-sm text-danger">{errorMessage(activate.error)}</p>}
        <div className="mt-5 flex flex-wrap gap-2">
          {canActivate && (
            <Button
              variant="primary"
              disabled={!review?.ready || activate.isPending}
              onClick={() =>
                activate.mutate(undefined, {
                  onSuccess: (row) => {
                    dialog.current?.close();
                    finish(`${row.label} is live.`);
                  },
                })
              }
            >
              Make it live
            </Button>
          )}
          <Button onClick={() => dialog.current?.close()}>Keep editing</Button>
        </div>
      </dialog>
    </>
  );
}

function WorkflowsContent() {
  const wanted = useSearchParams().get("name");
  const list = useQuery({ queryKey: ["workflows"], queryFn: () => api.workflows() });
  const rows = [...(list.data ?? [])].sort((a, b) => rank(a.name) - rank(b.name) || a.label.localeCompare(b.label));
  const name = rows.find((row) => row.name === wanted)?.name ?? rows[0]?.name;
  // HR works on the ones it can change. The rest run by themselves and are listed below.
  const tabs = rows.filter((row) => row.editable || row.name === name);
  const fixed = rows.filter((row) => !row.editable && row.name !== name);
  // The editor starts from the saved draft, so it must never open on a kept copy (gcTime 0).
  const flow = useQuery({
    queryKey: ["workflow-editor", name],
    queryFn: () => api.workflow(name as string),
    enabled: Boolean(name),
    refetchOnWindowFocus: false,
    gcTime: 0,
  });
  return (
    <>
      <PageHeader title="Workflows" description="Who does what, in order. Choose a step to see what it does or to change it. Nothing changes for anyone until you make it live." />
      {list.isError && <ErrorState error={list.error} onRetry={() => list.refetch()} />}
      {rows.length > 0 && (
        <nav aria-label="Workflows" className="mb-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-border [scrollbar-width:none]">
          {tabs.map((row) => (
            <Link
              key={row.name}
              href={`/workflows?name=${row.name}`}
              aria-current={row.name === name ? "page" : undefined}
              className={cn(
                "border-b-2 px-3.5 py-2.5 whitespace-nowrap",
                row.name === name ? "border-accent font-semibold" : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {row.label}
            </Link>
          ))}
        </nav>
      )}
      {(list.isPending || (name && flow.isPending)) && <LoadingState label="Loading the workflow" />}
      {flow.isError && <ErrorState error={flow.error} onRetry={() => flow.refetch()} />}
      {/* Another workflow starts the editor afresh. */}
      {flow.data && flow.data.name === name && <Editor key={flow.data.name} flow={flow.data} />}
      {fixed.length > 0 && (
        <p className="mt-6 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
          These run by themselves and cannot be changed here:
          {fixed.map((row) => (
            <Link key={row.name} href={`/workflows?name=${row.name}`} className="underline underline-offset-4 hover:text-foreground">
              {row.label}
            </Link>
          ))}
        </p>
      )}
    </>
  );
}

export default function WorkflowsPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading workflows" />}>
      <WorkflowsContent />
    </Suspense>
  );
}
