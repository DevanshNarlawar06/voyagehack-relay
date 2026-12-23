// The pieces that show who holds the work: the progress track, the holder badge and task facts.
import { Hand } from "lucide-react";

import { Badge, type Tone } from "@/components/ui";
import { cn, slaLabel } from "@/lib/format";
import { findComparison, markDifferences, type Holder, type HolderKind } from "@/lib/work";

const HOLDER_TONES: Record<HolderKind, Tone> = {
  relay: "accent",
  you: "mine",
  person: "turn",
  waiting: "turn",
  paused: "warn",
  failed: "bad",
  done: "good",
  cancelled: "neutral",
};

export function HolderBadge({ holder }: { holder: Holder }) {
  return (
    <Badge tone={HOLDER_TONES[holder.kind]}>
      {(holder.kind === "you" || holder.kind === "person") && <Hand className="size-3" aria-hidden />}
      {holder.label}
    </Badge>
  );
}

const LIVE: Record<HolderKind, string> = {
  relay: "bg-agent-ink",
  you: "bg-turn ring-1 ring-turn-ink/40",
  person: "bg-turn ring-1 ring-turn-ink/40",
  waiting: "bg-turn ring-1 ring-turn-ink/40",
  paused: "bg-warn",
  failed: "bg-danger",
  done: "bg-agent-ink/45",
  cancelled: "bg-border",
};

/** One segment per step. The live segment is larger and takes the colour of whoever holds it. */
export function ProgressTrack({
  done,
  total,
  holder,
  className,
}: {
  done: number;
  total: number;
  holder: HolderKind;
  className?: string;
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <div className="flex h-3.5 min-w-24 flex-1 items-center gap-0.5" role="img" aria-label={`${done} of ${total} steps done`}>
        {Array.from({ length: total }, (_, index) => (
          <span
            key={index}
            className={cn(
              "h-2 min-w-0.5 flex-1 rounded-[3px]",
              index < done ? "bg-agent-ink/45" : "bg-border",
              index === done && cn("h-3.5 flex-[2.4]", LIVE[holder]),
            )}
          />
        ))}
      </div>
      <span className="w-10 text-right text-[13px] text-muted-foreground tabular-nums" aria-hidden>
        {done}/{total}
      </span>
    </div>
  );
}

export function DueBadge({ due, now, mine = false }: { due: string | null; now: number; mine?: boolean }) {
  const sla = slaLabel(due, now);
  return <Badge tone={sla.overdue ? "bad" : mine ? "mine" : "neutral"}>{sla.text}</Badge>;
}

/** A task's facts. Two values that disagree are put side by side with the difference marked. */
export function TaskFacts({ facts, compareOnly = false }: { facts: Record<string, string>; compareOnly?: boolean }) {
  const comparison = findComparison(facts);
  const rest = comparison ? comparison.rest : Object.entries(facts);
  return (
    <div className="space-y-4">
      {comparison && (
        <dl className="grid gap-2.5 sm:grid-cols-2">
          {comparison.sides.map((side, index) => (
            <div key={side.label} className="rounded-md bg-muted px-3.5 py-3">
              <dt className="text-[13px] text-muted-foreground">{side.label}</dt>
              <dd className="mt-0.5 text-lg leading-snug font-semibold break-words">
                {markDifferences(side.value, comparison.sides[1 - index].value).map(({ word, differs }, position) => (
                  <span key={position}>
                    {position > 0 && " "}
                    {differs ? <mark className="rounded bg-turn px-1.5 text-turn-foreground">{word}</mark> : word}
                  </span>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {!compareOnly && rest.length > 0 && (
        <dl className="divide-y divide-border border-y border-border text-sm">
          {rest.map(([label, value]) => (
            <div key={label} className="grid gap-x-4 py-2.5 sm:grid-cols-[11rem_1fr]">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="font-medium break-words">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
