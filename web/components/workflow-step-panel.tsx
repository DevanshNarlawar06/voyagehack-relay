"use client";

import { Lock } from "lucide-react";
import { useState } from "react";

import { StepOwner } from "@/components/agent";
import { Button, Card, inputStyles } from "@/components/ui";
import { cn, roleLabel } from "@/lib/format";
import type { AddedStep, Agent, StepSettings } from "@/lib/types";
import type { DraftStep } from "@/lib/workflow-draft";

const FIELD = cn(inputStyles, "mt-1.5 h-10 w-full px-3");
const HOURS = [12, 24, 48, 72, 96, 120, 168];
const words = (hours: number) => (hours < 48 ? `${hours} hours` : hours % 24 === 0 ? `${hours / 24} days` : `${hours} hours`);
/** The usual choices plus whatever is set now, so opening the panel never changes a value. */
const choices = (current: number | null | undefined) => [...new Set([...HOURS, ...(current ? [current] : [])])].sort((a, b) => a - b);

type Block = AddedStep["block"];

function AddStep({ after, messageTo, onAdd }: { after: DraftStep; messageTo: string | null; onAdd: (step: AddedStep) => void }) {
  const [block, setBlock] = useState<Block | "">("");
  const [text, setText] = useState("");
  const [days, setDays] = useState(2);
  const [who, setWho] = useState<"hr_ops" | "manager">("hr_ops");
  return (
    <form
      className="mt-5 border-t border-border pt-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (!block) return;
        const base = { id: `hr_${block}_${Date.now().toString(36)}`, after: after.id };
        if (block === "wait") onAdd({ ...base, block, days });
        else if (block === "check") onAdd({ ...base, block, who, text: text.trim() });
        else onAdd({ ...base, block, text: text.trim() });
      }}
    >
      <label htmlFor="add-step" className="text-sm font-semibold">Add a step after this</label>
      <select id="add-step" value={block} onChange={(event) => setBlock(event.target.value as Block | "")} className={FIELD}>
        <option value="">Choose a step</option>
        <option value="check">Ask a person to check something</option>
        {messageTo && <option value="message">Send {messageTo} a message</option>}
        <option value="wait">Wait some days</option>
      </select>
      {block === "check" && (
        <div className="mt-3">
          <label htmlFor="add-who" className="text-sm font-semibold">Who checks</label>
          <select id="add-who" value={who} onChange={(event) => setWho(event.target.value as "hr_ops" | "manager")} className={FIELD}>
            <option value="hr_ops">HR</option>
            <option value="manager">A manager</option>
          </select>
        </div>
      )}
      {(block === "check" || block === "message") && (
        <div className="mt-3">
          <label htmlFor="add-text" className="text-sm font-semibold">{block === "check" ? "What to check" : "Message"}</label>
          <textarea id="add-text" rows={3} required maxLength={500} value={text} onChange={(event) => setText(event.target.value)} className={cn(FIELD, "h-auto py-2")} />
        </div>
      )}
      {block === "wait" && (
        <div className="mt-3">
          <label htmlFor="add-days" className="text-sm font-semibold">Days to wait</label>
          <input id="add-days" type="number" min={1} max={90} required value={days} onChange={(event) => setDays(Number(event.target.value))} className={FIELD} />
        </div>
      )}
      {block && <Button type="submit" className="mt-3">Add this step</Button>}
    </form>
  );
}

/** What the chosen step does, and the few things HR may change about it. */
export function WorkflowStepPanel({ step, agents, canEdit, messageTo, onSettings, onToggleRemoved, onAdd, onDropAdded }: {
  step: DraftStep;
  agents: Agent[];
  canEdit: boolean;
  messageTo: string | null;
  onSettings: (settings: StepSettings) => void;
  onToggleRemoved: () => void;
  onAdd: (step: AddedStep) => void;
  onDropAdded: () => void;
}) {
  const agent = agents.find((row) => row.id === step.agent);
  const lines: [string, string[]][] = [
    ["Is given", step.sees],
    ["Not shown", step.not_shown],
    ["Passes on", step.passes_on],
  ];
  const remind = step.remind_after_hours[0];
  return (
    <Card role="region" aria-label="Selected step" className="p-5 lg:sticky lg:top-4 lg:max-h-[calc(100dvh-2rem)] lg:overflow-y-auto">
      <div className="flex items-center gap-3">
        <StepOwner agent={step.agent} />
        <div>
          <h2 className="text-lg leading-tight font-semibold">{step.title}</h2>
          <p className="text-sm text-muted-foreground">{agent ? `${agent.name}. ${agent.how}` : roleLabel(step.role ?? "")}</p>
        </div>
      </div>
      <p className="mt-4 text-[15px]">{step.does}</p>
      {step.locked_because && (
        <p className="mt-3 flex gap-2 rounded-md bg-muted px-3 py-2.5 text-sm">
          <Lock className="mt-0.5 size-4 shrink-0" aria-hidden />
          This step stays. {step.locked_because}
        </p>
      )}
      <dl className="mt-4 text-sm">
        {lines
          .filter(([, values]) => values.length > 0)
          .map(([label, values]) => (
            <div key={label} className="grid grid-cols-[5.5rem_1fr] gap-3 border-t border-border py-2.5">
              <dt className="text-muted-foreground">{label}</dt>
              <dd>{values.join(", ")}</dd>
            </div>
          ))}
      </dl>
      {step.can_remind && !step.isRemoved && (
        <fieldset disabled={!canEdit} className="mt-3 grid gap-3 border-t border-border pt-4">
          <legend className="sr-only">Reminders</legend>
          <div>
            <label htmlFor="remind" className="text-sm font-semibold">First reminder after</label>
            <select
              id="remind"
              value={remind ?? ""}
              onChange={(event) => {
                const first = event.target.value ? [Number(event.target.value)] : [];
                // Later reminders stay as they are, as long as they still come later.
                const later = first.length ? step.remind_after_hours.slice(1).filter((hours) => hours > first[0]) : [];
                onSettings({ remind_after_hours: [...first, ...later] });
              }}
              className={FIELD}
            >
              <option value="">No reminder</option>
              {choices(remind).map((hours) => <option key={hours} value={hours}>{words(hours)}</option>)}
            </select>
            {step.remind_after_hours.length > 1 && (
              <p className="mt-1 text-[13px] text-muted-foreground">Then again after {step.remind_after_hours.slice(1).map(words).join(", ")}</p>
            )}
          </div>
          <div>
            <label htmlFor="escalate" className="text-sm font-semibold">Tell someone else after</label>
            <select id="escalate" value={step.escalate_after_hours ?? ""} onChange={(event) => onSettings({ escalate_after_hours: Number(event.target.value) })} className={FIELD}>
              {step.escalate_after_hours === null && <option value="" disabled>Not set</option>}
              {choices(step.escalate_after_hours).map((hours) => <option key={hours} value={hours}>{words(hours)}</option>)}
            </select>
          </div>
        </fieldset>
      )}
      {canEdit && step.isNew && <Button className="mt-4" onClick={onDropAdded}>Remove this step</Button>}
      {canEdit && !step.isNew && step.can_remove && (
        <Button className="mt-4" onClick={onToggleRemoved}>{step.isRemoved ? "Put this step back" : "Take this step out"}</Button>
      )}
      {canEdit && !step.isRemoved && <AddStep key={step.id} after={step} messageTo={messageTo} onAdd={onAdd} />}
    </Card>
  );
}
