"use client";

// The middle of the welcome page: the emails a new joiner costs today, and what Relay turns them into.
import { useState } from "react";

import { cn } from "@/lib/format";

const EMAILS = [
  { to: "IT", asks: "Laptop for Diya?", done: "Laptop approved", you: true, messy: "translate(-8px, 2px) rotate(-5deg)" },
  { to: "Admin", asks: "Access card request", done: "Access card issued", messy: "translate(12px, -14px) rotate(4deg)" },
  { to: "Finance", asks: "Payroll for a new joiner", done: "Payroll set up", messy: "translate(-10px, 2px) rotate(-3deg)" },
  { to: "Diya", asks: "Your PAN copy is blurry", done: "Documents checked", messy: "translate(6px, -12px) rotate(5deg)" },
  { to: "IT", asks: "Re: Laptop, any update?", done: "Email created", messy: "translate(14px, 8px) rotate(4deg)" },
  { to: "Finance", asks: "Following up on payroll", done: "PF registered", messy: "translate(-8px, 0) rotate(-5deg)" },
  { to: "Manager", asks: "Who is her buddy?", done: "Buddy found", messy: "translate(12px, 10px) rotate(3deg)" },
  { to: "IT", asks: "Re: Re: Laptop", done: "Manager briefed", messy: "translate(-12px, 4px) rotate(-4deg)" },
];

/** Eight scattered emails that a button straightens into finished work. */
export function WelcomeEmails() {
  const [handed, setHanded] = useState(false);

  return (
    <section className="overflow-hidden bg-[#f3f4f3] text-[#111]">
      <div className="mx-auto max-w-[1440px] px-5 py-16 sm:px-10 lg:px-14 lg:py-24">
        <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
          <h2 aria-live="polite" className="font-serif text-[clamp(36px,4.8vw,66px)] leading-[1.04] tracking-[-0.02em]">
            {handed ? "Done, and you sent none of them" : "Eight emails to hire one person"}
          </h2>
          <button
            type="button"
            onClick={() => setHanded(!handed)}
            className="min-h-13 rounded-lg bg-[#0b5a43] px-6 text-[17px] font-semibold text-white hover:bg-[#0b3b2e] focus-visible:outline-[#0b5a43]"
          >
            {handed ? "Bring the emails back" : "Hand them to Relay"}
          </button>
        </div>
        <ul className="mt-14 mb-6 grid gap-x-4 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
          {EMAILS.map(({ to, asks, done, you, messy }) => (
            <li
              key={asks}
              style={{ transform: handed ? "none" : messy }}
              className={cn(
                "flex min-h-[124px] flex-col justify-between rounded-xl px-5 py-5 text-[17px] transition-all duration-900 ease-[cubic-bezier(.3,1.1,.4,1)]",
                !handed && "bg-white shadow-[0_8px_22px_rgb(17_17_17/0.14)]",
                handed && (you ? "bg-[#c8f169]" : "bg-[#0b5a43] text-white"),
              )}
            >
              <span className={cn(!handed && "text-[#5a5f5b]", handed && (you ? "text-[#2b3a0a]" : "text-[#bfe6d3]"))}>
                {handed ? (you ? "You decided" : "Done") : `To ${to}`}
              </span>
              <span className="text-xl leading-tight font-semibold">{handed ? done : asks}</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
