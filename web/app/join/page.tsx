"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Logo } from "@/components/logo";
import { Button, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

// Signing in takes a click, so an email scanner that opens the link does not use it up.
function Join() {
  const token = useSearchParams().get("token");
  const router = useRouter();
  const { signIn } = useAuth();
  const join = useMutation({
    mutationFn: () => api.join(token as string),
    onSuccess: (session) => {
      signIn(session);
      router.replace("/");
    },
  });
  if (!token || join.isError) {
    return (
      <Card role="alert" className="p-6">
        <h1 className="text-2xl">This link does not work</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {join.isError ? errorMessage(join.error) : "Please open the full link from your message, or ask for a new one."}
        </p>
      </Card>
    );
  }
  return (
    <Card className="p-6">
      <h1 className="text-2xl">You are invited to Relay</h1>
      <p className="mt-2 text-sm text-muted-foreground">This link is only for you and works once.</p>
      <Button variant="primary" className="mt-5 w-full" disabled={join.isPending || join.isSuccess} onClick={() => join.mutate()}>
        {join.isPending || join.isSuccess ? "Opening…" : "Continue"}
      </Button>
    </Card>
  );
}

export default function JoinPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 p-4">
      <Logo />
      <Suspense>
        <Join />
      </Suspense>
    </main>
  );
}
