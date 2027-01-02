"use client";

import { useQueries, useQuery } from "@tanstack/react-query";

import { AgentMark } from "@/components/agent";
import { Card, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";

const FLOWS = ["hiring", "onboarding", "exit"];

export default function AgentsPage() {
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api.agents() });
  const flows = useQueries({
    queries: FLOWS.map((name) => ({ queryKey: ["workflow", name], queryFn: () => api.workflow(name), retry: false })),
  });
  // What each one is doing now. Left out for a role that may not see it.
  const activity = useQuery({
    queryKey: ["agent-activity"],
    queryFn: () => api.agentActivity(),
    retry: false,
    refetchInterval: ({ state }) => (state.status === "error" ? false : 10_000),
  });
  const loaded = flows.flatMap((flow) => (flow.data ? [flow.data] : []));
  return (
    <>
      <PageHeader
        title="Five agents. One job each."
        description="Each agent sees only what its job needs, starts fresh for every person, and passes on a short note. People make the big decisions."
      />
      {agents.isPending && <LoadingState label="Loading agents" />}
      {agents.isError && <ErrorState error={agents.error} onRetry={() => agents.refetch()} />}
      {agents.data && (
        <>
          <ul className="mb-10 grid border-y border-foreground md:grid-cols-5">
            {agents.data.map((agent) => {
              const now = activity.data?.find((row) => row.agent === agent.id);
              return (
                <li key={agent.id} className="border-border py-5 max-md:not-first:border-t md:px-4 md:py-6 md:not-first:border-l">
                  <AgentMark agent={agent.id} className="mb-5 size-11 text-agent-ink [--mark-gap:var(--background)]" />
                  <h2 className="font-serif text-[30px] leading-tight">{agent.name}</h2>
                  <p className="font-semibold">{agent.skill}</p>
                  <p className="mt-2 text-sm">{agent.does}</p>
                  <p className="mt-2 text-[13px] text-muted-foreground">{agent.how}</p>
                  {now && (
                    <p className="mt-4 text-[13px]">
                      <span className="block font-semibold">{now.working > 0 ? `${now.working} in progress` : "Free"}</span>
                      <span className="block text-muted-foreground">{now.done} done this week</span>
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
          <h2 className="mb-3 text-lg font-semibold">Where they work, and what they never see</h2>
          <Card className="divide-y divide-border">
            {agents.data.map((agent) => (
              <section key={agent.id} aria-label={agent.name} className="grid gap-x-6 gap-y-3 p-5 text-sm md:grid-cols-[6rem_repeat(4,minmax(0,1fr))]">
                <h3 className="text-[15px] font-semibold">{agent.name}</h3>
                {loaded.map((flow) => {
                  const titles = flow.step_list.filter((step) => step.agent === agent.id).map((step) => step.title);
                  return (
                    <div key={flow.name}>
                      <p className="mb-1 text-[13px] text-muted-foreground">{flow.label}</p>
                      {titles.length > 0 ? <ul className="space-y-0.5">{titles.map((title) => <li key={title}>{title}</li>)}</ul> : <p>Not needed</p>}
                    </div>
                  );
                })}
                <div>
                  <p className="mb-1 text-[13px] text-muted-foreground">Never sees</p>
                  <p>{agent.never_sees}</p>
                </div>
              </section>
            ))}
          </Card>
          <p className="mt-4 text-sm text-muted-foreground">Your workflow fixes the order of work. No AI decides who does what next.</p>
        </>
      )}
    </>
  );
}
