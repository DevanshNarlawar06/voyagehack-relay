"use client";

// The parts of a task a person needs around the decision itself: what is missing, encrypted
// details on request, what to fill in, and what Relay did afterwards.
import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleCheck, Eye, Loader2 } from "lucide-react";
import Link from "next/link";

import { Button, inputStyles } from "@/components/ui";
import { TaskFacts } from "@/components/work";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, humanize, roleLabel } from "@/lib/format";
import type { HumanTask, TaskChoice, TaskInput } from "@/lib/types";

/** An option in words. The API words it; fixtures fall back to the option's own name. */
export function choiceOf(task: HumanTask, option: string): TaskChoice {
  const given = task.context_packet.choices?.find((choice) => choice.option === option);
  if (given) return given;
  const suggested = task.context_packet.suggested_option;
  const needs_reason = /reject|override|refer/.test(option) || (Boolean(suggested) && option !== suggested);
  return { option, label: humanize(option), effect: null, needs_reason };
}

/** What to do here, and what the joiner or another system has not given yet. */
export function TaskHelp({ task }: { task: HumanTask }) {
  const { help, missing } = task.context_packet;
  return (
    <>
      {help && help !== task.context_packet.summary && <p className="text-sm">{help}</p>}
      {missing && missing.length > 0 && (
        <div className="rounded-md bg-muted px-4 py-3 text-sm">
          <p className="font-semibold">Still missing</p>
          <ul className="mt-1 list-disc pl-5">
            {missing.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

/** Encrypted details are fetched only when asked for, and the API records who looked. */
export function HiddenFacts({ task }: { task: HumanTask }) {
  const names = task.context_packet.hidden_facts ?? [];
  const reveal = useMutation({ mutationFn: () => api.revealTask(task.id), gcTime: 0 });
  if (names.length === 0) return null;
  if (reveal.data) return <TaskFacts facts={reveal.data} />;
  return (
    <div className="text-sm">
      <Button size="sm" disabled={reveal.isPending} onClick={() => reveal.mutate()}>
        <Eye className="size-4" aria-hidden /> Show encrypted details
      </Button>
      <p className="mt-1.5 text-[13px] text-muted-foreground">{names.join(", ")}. Looking is recorded in the audit log.</p>
      {reveal.isError && (
        <p role="alert" className="mt-1 text-danger">
          {errorMessage(reveal.error)}
        </p>
      )}
    </div>
  );
}

/** The fields that go with the chosen option. */
export function OptionInputs({
  id,
  inputs,
  values,
  onChange,
}: {
  id: string;
  inputs: TaskInput[];
  values: Record<string, string>;
  onChange: (name: string, value: string) => void;
}) {
  return inputs.map((input) => {
    const field = `${id}-${input.name}`;
    const shared = {
      id: field,
      required: input.required,
      value: values[input.name] ?? "",
      className: cn(inputStyles, "mt-1 h-9 w-full max-w-sm px-3"),
    };
    return (
      <div key={input.name}>
        <label className="block text-sm font-semibold" htmlFor={field}>
          {input.label}
          {input.required ? "" : " (optional)"}
        </label>
        {input.type === "choice" ? (
          <select {...shared} onChange={(event) => onChange(input.name, event.target.value)}>
            <option value="">Choose one</option>
            {input.choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        ) : (
          <input {...shared} type={input.type === "date" ? "date" : "text"} autoComplete="off" onChange={(event) => onChange(input.name, event.target.value)} />
        )}
        {input.help && <p className="mt-1 text-[13px] text-muted-foreground">{input.help}</p>}
      </div>
    );
  });
}

export interface Decided {
  task: HumanTask;
  label: string;
}

/** After a decision: what was recorded, what Relay has done with it, and who has the work now. */
export function DecisionResult({ decided }: { decided: Decided }) {
  const { hasRole } = useAuth();
  const { task, label } = decided;
  const result = useQuery({
    queryKey: ["task-result", task.id],
    queryFn: () => api.taskResult(task.id),
    // Relay may still be working. Stop once it has finished or someone else has to act.
    refetchInterval: (query) => (query.state.data?.settled || query.state.data?.waiting_on ? false : 1_500),
  });
  const next = result.data;
  const working = !result.isError && (!next || (!next.settled && !next.waiting_on));
  return (
    <div role="status" className="mb-6 rounded-lg bg-agent-tint px-4 py-3 text-sm text-agent-ink">
      <p className="flex items-center gap-2 font-semibold">
        <CircleCheck className="size-[18px] shrink-0" aria-hidden />
        Decision recorded. {task.title}: {label}
      </p>
      <p className="mt-1 flex flex-wrap items-center gap-x-2 pl-[26px]">
        {working && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
        {result.isError ? "Relay could not show what happened next. The decision is saved." : (next?.summary ?? "Relay is carrying it out.")}
        {next?.waiting_on && (
          <span>{hasRole(next.waiting_on) ? "This one is for you." : `Waiting for ${roleLabel(next.waiting_on)}.`}</span>
        )}
        {task.run_id && task.may_open_run && (
          <Link href={`/runs/${task.run_id}`} className="font-semibold underline">
            See the run
          </Link>
        )}
      </p>
    </div>
  );
}
