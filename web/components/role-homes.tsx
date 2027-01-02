"use client";

// Home for people whose work is one thing: the Owner sets the company up, a joiner follows their own onboarding.
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, FileUp, FileUser, KeyRound, MessageCircle, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/format";

function Box({ href, icon: Icon, title, text }: { href: string; icon: LucideIcon; title: string; text: string }) {
  return (
    <Link
      href={href}
      className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-5 transition-colors hover:border-accent/60 focus-visible:border-accent/60"
    >
      <span className="flex items-center gap-2.5 font-semibold">
        <Icon className="size-[18px] text-muted-foreground" strokeWidth={1.7} aria-hidden />
        {title}
      </span>
      <span className="text-sm text-muted-foreground">{text}</span>
    </Link>
  );
}

export function OwnerHome() {
  return (
    <>
      <PageHeader title="Set up your company" description="Bring your people in, then hand over to HR." />
      <div className="grid gap-4 sm:grid-cols-2 lg:max-w-3xl">
        <Box href="/import" icon={FileUp} title="Import people" text="A one-time move from your old HR system." />
        <Box href="/team" icon={KeyRound} title="People with access" text="Invite the people who run HR." />
      </div>
    </>
  );
}

function EmployeeBoxes() {
  return (
    <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
      <Box href="/chat" icon={MessageCircle} title="Ask Relay" text="Leave, policies and everyday HR questions." />
      <Box href="/data-requests" icon={FileUser} title="My data" text="See, correct or erase what we hold about you." />
    </div>
  );
}

const ASKS = {
  documents: { title: "Send your documents", text: "Your PAN, Aadhaar, bank proof and a photo.", button: "Send documents", path: "/upload" },
  policies: { title: "Read the company policies", text: "It takes a few minutes.", button: "Read policies", path: "/acknowledge" },
};

/** A new joiner's page, which becomes an employee's once their documents are checked. */
export function MyHome() {
  const { session, signIn } = useAuth();
  const mine = useQuery({ queryKey: ["my-onboarding"], queryFn: () => api.myOnboarding(), refetchInterval: 15_000 });
  const roles = mine.data?.roles;
  useEffect(() => {
    if (session && roles && roles.join() !== session.user.roles.join()) signIn({ ...session, user: { ...session.user, roles } });
  }, [session, roles, signIn]);
  const employee = (roles ?? session?.user.roles)?.includes("employee");
  const open = useMutation({
    mutationFn: () => api.myOnboardingLink(),
    onSuccess: ({ todo, token }) => window.location.assign(`${ASKS[todo].path}?token=${encodeURIComponent(token)}`),
  });
  const title = `Welcome, ${session?.user.display_name.split(" ")[0] ?? ""}`;
  if (mine.isPending) return <LoadingState label="Loading your onboarding" />;
  if (mine.isError) {
    const none = mine.error instanceof ApiError && mine.error.status === 404;
    return none && employee ? (
      <>
        <PageHeader title={title} />
        <EmployeeBoxes />
      </>
    ) : none ? (
      <EmptyState title="Your onboarding has not started yet" />
    ) : (
      <ErrorState error={mine.error} onRetry={() => mine.refetch()} />
    );
  }
  const { role_title, department, joining_date, stages, todo, employee_code } = mine.data;
  const finished = stages.every((stage) => stage.status === "done");
  const joins = joining_date && `joining ${new Date(joining_date).toLocaleDateString("en-IN", { day: "numeric", month: "long", timeZone: "UTC" })}`;
  return (
    <>
      <PageHeader title={title} description={[role_title, department, joins].filter(Boolean).join(", ")} />
      <div className="max-w-2xl space-y-6">
        {employee && employee_code && (
          <p className="text-sm">
            Your documents are checked. Your employee number is <span className="font-semibold">{employee_code}</span>.
          </p>
        )}
        {todo ? (
          <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
            <div>
              <h2 className="font-semibold">{ASKS[todo].title}</h2>
              <p className="text-sm text-muted-foreground">{ASKS[todo].text}</p>
            </div>
            <Button variant="primary" disabled={open.isPending} onClick={() => open.mutate()}>
              {ASKS[todo].button}
            </Button>
            {open.isError && (
              <p role="alert" className="w-full text-sm text-danger">
                {errorMessage(open.error)}
              </p>
            )}
          </Card>
        ) : finished ? null : (
          <p className="text-sm text-muted-foreground">Nothing for you to do right now.</p>
        )}
        <Card>
          <ol aria-label="Your onboarding" className="divide-y divide-border">
            {stages.map(({ label, status }) => (
              <li key={label} className={cn("flex items-center gap-3 px-5 py-3.5", status === "later" && "text-muted-foreground")}>
                <span
                  aria-hidden
                  className={cn(
                    "grid size-5 shrink-0 place-items-center rounded-full border border-border",
                    status === "done" && "border-transparent bg-good text-background",
                    status === "now" && "border-2 border-accent",
                  )}
                >
                  {status === "done" && <Check className="size-3.5" strokeWidth={3} />}
                </span>
                <span className={cn("flex-1", status === "now" && "font-semibold")}>{label}</span>
                <span className="text-sm text-muted-foreground">{{ done: "Done", now: "Now", later: "" }[status]}</span>
              </li>
            ))}
          </ol>
        </Card>
        {employee && <EmployeeBoxes />}
      </div>
    </>
  );
}
