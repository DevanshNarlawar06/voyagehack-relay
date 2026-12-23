"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Card, inputStyles } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/format";
import type { Ask } from "@/lib/hiring";

const QUESTIONS: Record<Exclude<Ask, "interview">, { title: string; yes: string; option: string; done: string }> = {
  shortlist: { title: "Should we meet this person?", yes: "Yes, shortlist", option: "shortlist", done: "Shortlisted. The interview is being booked." },
  final_choice: { title: "Do we want to hire this person?", yes: "Yes, hire", option: "choose", done: "Recorded. HR will prepare the offer." },
};
const OPINIONS = [
  ["yes", "Would hire"],
  ["not_sure", "Not sure"],
  ["no", "Would not hire"],
] as const;

/** The one decision waiting for the reader, on the applicant's own page beside the evidence. */
export function ApplicantDecision({ ask, taskId, onDone }: { ask: Ask; taskId: string; onDone: (message: string) => void }) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const [opinion, setOpinion] = useState("");
  const [missing, setMissing] = useState(false);
  const decide = useMutation({
    mutationFn: ({ option, output }: { option: string; done: string; output?: Record<string, string> }) =>
      api.decideTask(taskId, option, output ? "" : text.trim(), output),
    onSuccess: (_, { done }) => {
      for (const key of ["applicant", "applicants", "jobs", "tasks", "runs"]) void client.invalidateQueries({ queryKey: [key] });
      onDone(done);
    },
  });
  const failed = decide.isError && (
    <p role="alert" className="mt-3 text-sm text-danger">
      {errorMessage(decide.error)}
    </p>
  );
  const frame = "mb-6 border-turn-ink/60 p-5 dark:border-turn/60";

  if (ask === "interview") {
    return (
      <Card role="region" aria-label="Your turn" className={frame}>
        <h2 className="text-lg font-semibold">How did the interview go?</h2>
        <p className="mt-1 text-sm text-muted-foreground">Write what you saw. You will see the score after you send this, so it does not sway you.</p>
        <form
          className="mt-3"
          onSubmit={(event) => {
            event.preventDefault();
            decide.mutate({ option: "send_notes", done: "Notes saved. You can make the final choice now.", output: { notes: text.trim(), recommendation: opinion } });
          }}
        >
          <label htmlFor="notes" className="text-sm font-semibold">Interview notes</label>
          <textarea id="notes" rows={3} required minLength={3} maxLength={2000} value={text} onChange={(event) => setText(event.target.value)} className={cn(inputStyles, "mt-1.5 w-full px-3 py-2")} />
          <fieldset className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
            <legend className="sr-only">What do you think?</legend>
            {OPINIONS.map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 pointer-coarse:min-h-11">
                <input type="radio" name="opinion" required value={value} checked={opinion === value} onChange={() => setOpinion(value)} className="size-4 accent-accent" />
                {label}
              </label>
            ))}
          </fieldset>
          <Button type="submit" variant="primary" className="mt-4" disabled={decide.isPending}>Send notes</Button>
        </form>
        {failed}
      </Card>
    );
  }

  const question = QUESTIONS[ask];
  return (
    <Card role="region" aria-label="Your turn" className={frame}>
      <h2 className="text-lg font-semibold">{question.title}</h2>
      <label htmlFor="reason" className="mt-3 block text-sm font-semibold">
        Your reason. Needed for a no
      </label>
      <input
        id="reason"
        maxLength={500}
        autoComplete="off"
        value={text}
        aria-invalid={missing || undefined}
        aria-describedby={missing ? "reason-missing" : undefined}
        onChange={(event) => {
          setText(event.target.value);
          setMissing(false);
        }}
        className={cn(inputStyles, "mt-1.5 h-10 w-full px-3")}
      />
      {missing && (
        <p id="reason-missing" role="alert" className="mt-1.5 text-sm text-danger">
          Please say why. The reason stays on record. It is not sent to the applicant.
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="primary" disabled={decide.isPending} onClick={() => decide.mutate({ option: question.option, done: question.done })}>
          {question.yes}
        </Button>
        <Button
          disabled={decide.isPending}
          onClick={() => {
            if (!text.trim()) return setMissing(true);
            decide.mutate({ option: "reject", done: "Recorded. Quill will send a kind note." });
          }}
        >
          No
        </Button>
      </div>
      {failed}
    </Card>
  );
}
