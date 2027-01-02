"use client";

import { useMutation } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { BackToMine } from "@/components/back-to-mine";
import { Logo } from "@/components/logo";
import { Button, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

// The policies POST /policies/acknowledgements asks for, with what each one comes down to.
const POLICIES = [
  {
    id: "code_of_conduct",
    title: "Code of conduct",
    points: ["Treat colleagues, customers and partners with respect.", "Tell your manager about any conflict of interest.", "Keep company and customer information private."],
  },
  {
    id: "posh",
    title: "Prevention of sexual harassment",
    points: ["Sexual harassment is not tolerated, at work or online.", "You can report it in confidence, and a report goes to people, never to an automated answer.", "Nobody may be punished for reporting in good faith."],
  },
  {
    id: "it_acceptable_use",
    title: "Using company IT",
    points: ["Use your laptop and accounts for work, and never share your passwords.", "Install only approved software.", "Report a lost device or a suspicious message straight away."],
  },
];

function AcknowledgeForm() {
  const token = useSearchParams().get("token");
  const [accepted, setAccepted] = useState<string[]>([]);
  const send = useMutation({ mutationFn: () => api.acknowledgePolicies(token as string, accepted) });

  if (!token) {
    return (
      <Card role="alert" className="p-6">
        <h1 className="font-semibold">This link is incomplete</h1>
        <p className="mt-1 text-sm text-muted-foreground">Please open the full link from your message, or ask HR for a new one.</p>
      </Card>
    );
  }
  if (send.isSuccess) {
    return (
      <Card role="status" className="flex flex-col items-center gap-2 p-8 text-center">
        <CheckCircle2 className="size-7 text-good" aria-hidden />
        <h1 className="font-semibold">Thank you, that is recorded</h1>
        <p className="text-sm text-muted-foreground">There is nothing else you need to do here. See you on your first day.</p>
        <BackToMine />
      </Card>
    );
  }

  const submit = (event: FormEvent) => {
    event.preventDefault();
    send.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-4">
      <div>
        <h1 className="text-[26px] leading-tight">Our policies</h1>
        <p className="mt-1 text-sm text-muted-foreground">The main points of each. Ask HR if you want the full text or something is unclear.</p>
      </div>
      <Card className="divide-y divide-border">
        {POLICIES.map(({ id, title, points }) => (
          <section key={id} className="p-5">
            <h2 className="font-semibold">{title}</h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              {points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
            <label className="mt-3 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-accent"
                aria-label={`I have read and accept: ${title}`}
                checked={accepted.includes(id)}
                onChange={(event) =>
                  setAccepted((current) => (event.target.checked ? [...current, id] : current.filter((policy) => policy !== id)))
                }
              />
              I have read and accept this
            </label>
          </section>
        ))}
      </Card>
      {send.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(send.error)}
        </p>
      )}
      <Button type="submit" variant="primary" className="w-full" disabled={accepted.length < POLICIES.length || send.isPending}>
        {send.isPending ? "Sending…" : "Accept the policies"}
      </Button>
    </form>
  );
}

export default function AcknowledgePage() {
  return (
    <main className="mx-auto max-w-lg space-y-7 p-4 py-8">
      <Logo />
      <Suspense fallback={null}>
        <AcknowledgeForm />
      </Suspense>
    </main>
  );
}
