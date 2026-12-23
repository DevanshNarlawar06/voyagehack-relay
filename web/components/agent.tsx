// The five agents' marks, and the circle that shows who has a step: forest for an agent, lime for a person.
import { UserRound } from "lucide-react";

import { cn } from "@/lib/format";
import type { AgentId } from "@/lib/types";

const PATHS: Record<Exclude<AgentId, "gauge">, string> = {
  folio: "M11 4v16c-3-2.5-6-3-9-3V5c3 0 6 .5 9-1zM13 4v16c3-2.5 6-3 9-3V5c-3 0-6 .5-9-1z",
  quill: "M20 2C9 2 3 9 3 20L20 2zM22 4c0 11-6 17-17 18L22 4z",
  dispatch: "M2 3h7l9 9-9 9H2l9-9zM13.5 3H16l7 9-7 9h-2.5l7-9z",
  tempo: "M12 12V1.5A10.5 10.5 0 0 1 22.5 12zM10 3.7v3.2A5.5 5.5 0 1 0 17.1 14h3.2A8.5 8.5 0 1 1 10 3.7z",
};

/** An agent's logo in the current text colour. */
export function AgentMark({ agent, className }: { agent: AgentId; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden className={className}>
      {agent === "gauge" ? (
        <>
          <path d="M2 18a10 10 0 0 1 20 0h-5a5 5 0 0 0-10 0z" />
          <path d="M12 20.5a2.5 2.5 0 0 1-1.5-4.5L18 5l-3.7 13a2.5 2.5 0 0 1-2.3 2.5z" className="stroke-(--mark-gap,var(--agent))" strokeWidth={1.5} />
        </>
      ) : (
        <path d={PATHS[agent]} />
      )}
    </svg>
  );
}

/** Who has a step. Decorative: the name is always written next to it. */
export function StepOwner({ agent, busy, className }: { agent: AgentId | null; busy?: boolean; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-full",
        agent ? "bg-agent text-white" : "bg-turn text-turn-foreground",
        className,
      )}
    >
      {agent ? (
        <AgentMark agent={agent} className={cn("size-[18px]", busy && "motion-safe:animate-pulse")} />
      ) : (
        <UserRound className="size-[18px]" strokeWidth={2} />
      )}
    </span>
  );
}
