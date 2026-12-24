"use client";

import { Check } from "lucide-react";
import { useEffect, useRef, useState } from "react";

const ANSWERS = [
  { label: "Use the PAN name", result: "Offer corrected. The agents are already on the next step." },
  { label: "Ask for a new scan", result: "Tempo is asking for a new one, and will send the reminders." },
];

/** The decision from the console's inbox, to try out. */
export function DecisionCard() {
  const [answer, setAnswer] = useState<number | null>(null);
  const [tried, setTried] = useState(false);
  const result = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (tried && answer !== null) result.current?.focus({ preventScroll: true });
  }, [answer, tried]);

  return (
    <div className="w-full max-w-[520px] rounded-[10px] bg-[#0b0c0b] p-6 text-[#f2f3f1] shadow-[0_30px_80px_rgb(0_0_0/0.4)] sm:p-8">
      <p className="mb-4 w-fit rounded-full bg-turn px-3 py-1 text-sm font-semibold text-turn-foreground">Due in 4h</p>
      <h3 className="text-xl font-semibold">PAN name does not match the offer</h3>
      <p className="mt-1 text-[#a3aaa5]">Vivaan Reddy, Analyst</p>
      <dl className="mt-6 grid grid-cols-2 gap-2.5">
        <div className="rounded-md bg-[#1e211f] p-4">
          <dt className="text-sm text-[#a3aaa5]">Name on offer</dt>
          <dd className="mt-1 text-lg font-semibold">Vivaan Reddy</dd>
        </div>
        <div className="rounded-md bg-[#1e211f] p-4">
          <dt className="text-sm text-[#a3aaa5]">Name on PAN</dt>
          <dd className="mt-1 text-lg font-semibold">
            Vivaan <span className="rounded-sm bg-turn px-1 text-turn-foreground">K</span> Reddy
          </dd>
        </div>
      </dl>
      <div className="mt-6 grid min-h-[104px] content-start gap-2.5 sm:min-h-[52px]">
        {answer === null ? (
          <div className="flex flex-wrap gap-2.5">
            {ANSWERS.map(({ label }, i) => (
              <button
                key={label}
                type="button"
                onClick={() => {
                  setTried(true);
                  setAnswer(i);
                }}
                className="min-h-12 flex-1 rounded-md border border-turn px-4 font-semibold whitespace-nowrap transition-colors first:bg-turn first:text-turn-foreground hover:bg-[#2b2f2c] first:hover:bg-[#d8f98a] focus-visible:outline-turn"
              >
                {label}
              </button>
            ))}
          </div>
        ) : (
          <div className="flex items-start justify-between gap-5">
            <p ref={result} tabIndex={-1} role="status" className="flex gap-3 leading-snug outline-none">
              <Check className="mt-0.5 size-5 shrink-0 text-turn" aria-hidden />
              {ANSWERS[answer].result}
            </p>
            <button
              type="button"
              onClick={() => setAnswer(null)}
              className="-my-2.5 min-h-11 shrink-0 text-[#a3aaa5] underline underline-offset-4 hover:text-white focus-visible:outline-turn"
            >
              Undo
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
