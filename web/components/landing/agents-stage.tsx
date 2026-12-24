"use client";

// The agents, one at a time: the stage stays put while the page scrolls past it.
import { useCallback, useRef, useState } from "react";

import { cn } from "@/lib/format";
import { useScrollRect } from "@/lib/use-scroll-rect";

import { AgentShape } from "./agent-shape";
import styles from "./landing.module.css";

// Wording follows definitions/console/agents.yaml.
const AGENTS = [
  { id: "folio", name: "Folio", skill: "Reads", does: "Resumes, ID documents and letters, turned into plain facts.", blind: "What the job needs, so it can’t read with an answer in mind." },
  { id: "gauge", name: "Gauge", skill: "Compares", does: "Facts against needs, names against names, dates against your rules.", blind: "In hiring, the resume itself, or any name, age or photo." },
  { id: "quill", name: "Quill", skill: "Writes", does: "Invites, welcome notes, handover plans and kind refusals.", blind: "The score, or why a decision was made." },
  { id: "dispatch", name: "Dispatch", skill: "Arranges", does: "Interviews, laptops, access cards and payroll.", blind: "The score, the resume or the interview notes." },
  { id: "tempo", name: "Tempo", skill: "Follows up", does: "Asks, reminds, and tells you when something is stuck.", blind: "What is inside a document. Only whether it arrived." },
];

// Who has each step of the onboarding workflow (definitions/console/workflows.yaml), in order.
const STEPS: [agent: number, title: string][] = [
  [1, "Open the record"], [1, "Work out the terms"], [4, "Prepare the upload link"], [4, "Ask for documents"],
  [4, "Wait for documents"], [0, "Collect the documents"], [0, "Read the documents"], [1, "Compare the details"],
  [1, "Note when they were checked"], [3, "Give an employee number"], [3, "Create the email account"],
  [1, "Choose the laptop"], [3, "Order the laptop"], [3, "Issue the access card"], [3, "Set up payroll"],
  [3, "Register for provident fund"], [1, "Choose a buddy"], [2, "Write the welcome note"],
  [3, "Send the welcome note"], [3, "Plan day one"], [4, "Wait for policies to be read"], [1, "Ready for day one"],
];

/** Part of each agent's turn spent holding still before it changes into the next. */
const HOLD = 0.6;

export function AgentsStage() {
  const ref = useRef<HTMLDivElement>(null);
  const position = useRef(0);
  const [active, setActive] = useState(0);

  const move = useCallback((rect: DOMRect, height: number) => {
    const progress = Math.min(Math.max(-rect.top / (rect.height - height), 0), 1);
    const turn = Math.min(progress * AGENTS.length, AGENTS.length - 0.001);
    const index = Math.floor(turn);
    const x = index === AGENTS.length - 1 ? 0 : Math.max((turn - index - HOLD) / (1 - HOLD), 0);
    const eased = x * x * (3 - 2 * x);
    position.current = index + eased;
    setActive(eased > 0.5 ? index + 1 : index);
  }, []);
  useScrollRect(ref, move);

  const goTo = (index: number) => {
    const stage = ref.current;
    if (!stage) return;
    const top = stage.getBoundingClientRect().top + scrollY;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    scrollTo({
      top: top + ((index + 0.25) / AGENTS.length) * (stage.offsetHeight - innerHeight),
      behavior: still ? "auto" : "smooth",
    });
  };

  const mine = STEPS.filter(([agent]) => agent === active);

  return (
    <div ref={ref} className="relative h-[560vh]">
      <div className="sticky top-0 mx-auto grid h-svh w-[min(1200px,100%-2*clamp(16px,4vw,56px))] grid-rows-[minmax(0,1fr)_auto] overflow-hidden">
        <div className="grid min-h-0 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:grid-rows-1">
          <AgentShape position={position} className="grid min-h-0 place-items-center overflow-hidden lg:order-2" />
          <div className="grid self-center pb-6 lg:pb-0">
            {AGENTS.map((agent, i) => (
              <article key={agent.id} data-on={i === active} className={styles.agent}>
                <p className="w-fit border border-white/25 px-2 py-1 font-mono text-[13px] leading-none">{agent.skill}</p>
                <h3 className="mt-4 font-serif text-[clamp(46px,6vw,84px)] leading-[0.98] tracking-[-0.04em]">{agent.name}</h3>
                <p className="mt-4 max-w-[24em] leading-snug text-white/85 lg:mt-5 lg:text-lg">{agent.does}</p>
                <p className="mt-5 max-w-[26em] border-t border-white/20 pt-4 text-[15px] leading-snug text-white/60 lg:mt-8">
                  <span className="text-white">Never sees. </span>
                  {agent.blind}
                </p>
              </article>
            ))}
          </div>
        </div>

        <div className="border-t border-white/20 pt-4 pb-5 lg:pb-8">
          <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1 text-[15px]">
            <p>
              {mine.length} of {STEPS.length} steps in an onboarding
            </p>
            <p className="hidden truncate text-white/60 md:block">{mine.slice(0, 3).map(([, title]) => title).join(", ")}</p>
          </div>
          <div aria-hidden className="mt-3 flex gap-[3px]">
            {STEPS.map(([agent], i) => (
              <span
                key={i}
                className={cn(
                  "h-2.5 flex-1 origin-bottom transition-[background-color,transform] duration-500",
                  agent === active ? "scale-y-[2] bg-turn" : "bg-white/18",
                )}
                style={{ transitionDelay: `${i * 12}ms` }}
              />
            ))}
          </div>
          <div className="mt-2 flex justify-between sm:justify-start sm:gap-7">
            {AGENTS.map((agent, i) => (
              <button
                key={agent.id}
                type="button"
                aria-current={i === active}
                onClick={() => goTo(i)}
                className="min-h-11 text-[15px] text-white/55 transition-colors hover:text-white focus-visible:outline-turn aria-[current=true]:text-white"
              >
                {agent.name}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
