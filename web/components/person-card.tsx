// Someone waiting for a decision, with just enough to know whom to open first.
import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Avatar } from "@/components/ui";
import { DueBadge } from "@/components/work";
import type { HumanTask } from "@/lib/types";
import type { Subject } from "@/lib/use-subjects";

/** What the resume leaves out, in one line. Says nothing when the score is not there or not for the reader. */
function resumeLine({ applicant }: Subject): { label: string; text: string } | null {
  if (!applicant) return null;
  if (applicant.not_shown.length > 0) return { label: "Not shown in the resume", text: applicant.not_shown.join(", ") };
  return applicant.score === null ? null : { label: "Resume", text: "No must-have is missing" };
}

export function PersonCard({ task, subject, now }: { task: HumanTask; subject: Subject; now: number }) {
  const { applicant, name = task.title, detail, href } = subject;
  const line = resumeLine(subject);
  return (
    <Link
      href={href}
      className="group flex h-full flex-col rounded-xl border border-border bg-surface p-5 transition-colors duration-200 hover:border-accent/60"
    >
      <span className="flex items-start gap-3">
        <Avatar name={name} className="size-10" />
        <span className="min-w-0 flex-1 leading-snug">
          <span className="block text-[17px] font-semibold">{name}</span>
          {detail && <span className="block text-sm text-muted-foreground">{detail}</span>}
        </span>
        {typeof applicant?.score === "number" && (
          <span className="text-right">
            <span className="block font-serif text-[34px] leading-none">{applicant.score}</span>
            <span className="text-xs text-muted-foreground">out of 100</span>
          </span>
        )}
      </span>
      <span className="mt-4 block flex-1 text-sm leading-snug">
        {line ? (
          <>
            <span className="block text-[13px] text-muted-foreground">{line.label}</span>
            {line.text}
          </>
        ) : (
          !applicant && <span className="line-clamp-2 text-muted-foreground">{task.context_packet.summary}</span>
        )}
      </span>
      <span className="mt-4 flex min-h-6 items-center justify-between gap-3 text-sm font-semibold text-accent">
        <span className="inline-flex items-center gap-1.5">
          Open
          <ArrowRight className="size-4 transition-transform duration-200 group-hover:translate-x-0.5" aria-hidden />
        </span>
        {task.sla_due_at && <DueBadge due={task.sla_due_at} now={now} mine />}
      </span>
    </Link>
  );
}
