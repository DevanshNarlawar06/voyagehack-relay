"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { FlutedGlass } from "@/components/landing/fluted-glass";
import { Logo } from "@/components/logo";
import { ErrorState, LoadingState } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { roleLabel } from "@/lib/format";

const FIELD =
  "h-[52px] w-full rounded-lg border border-transparent bg-[#1a1c1b] px-4 text-base text-white placeholder:text-[#8d938e] focus-visible:border-turn focus-visible:outline-none";

// Always dark, like the picture beside the form.
export default function LoginPage() {
  const { session, signIn } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const users = useQuery({ queryKey: ["demo-users"], queryFn: () => api.demoUsers() });
  const login = useMutation({
    mutationFn: (address: string) => api.login(address, password),
    onSuccess: signIn,
  });

  useEffect(() => {
    if (session) router.replace("/");
  }, [session, router]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (email.trim()) login.mutate(email.trim().toLowerCase());
  };

  const secret = api.isDemoData ? "Password" : "Access code";

  return (
    <main className="dark grid min-h-dvh bg-black p-3 text-white [color-scheme:dark] sm:p-5 lg:grid-cols-2">
      <aside className="relative isolate flex min-h-[260px] flex-col justify-between overflow-hidden rounded-[22px] p-6 sm:p-9 lg:sticky lg:top-5 lg:h-[calc(100dvh-40px)] lg:p-11">
        <FlutedGlass level={0.62} swell={0.45} className="-z-10" />
        <Link href="/welcome" aria-label="Relay, back to the home page" className="w-fit text-[#0b0c0b]">
          <Logo className="text-[42px]" />
        </Link>
        <p className="text-[clamp(34px,4.6vw,68px)] leading-[1.02] font-medium tracking-[-0.04em]">
          Your decisions <span className="block">are <span className="font-serif font-normal tracking-[-0.03em]">waiting.</span></span>
        </p>
      </aside>

      <section className="grid place-items-center px-3 py-12 sm:px-10">
        <div className="w-full max-w-[380px]">
          <h1 className="text-center font-sans text-[34px] leading-tight font-medium tracking-[-0.03em]">Sign in</h1>

          <form className="mt-8 grid gap-3" onSubmit={submit}>
            <label htmlFor="email" className="sr-only">Work email</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="Work email"
              className={FIELD}
            />
            <label htmlFor="password" className="sr-only">{secret}</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={secret}
              className={FIELD}
            />
            <button
              type="submit"
              disabled={login.isPending || !email.trim()}
              className="h-[52px] rounded-lg bg-white font-semibold text-black transition-colors hover:bg-turn focus-visible:outline-turn disabled:bg-white/85 disabled:text-black/60"
            >
              {login.isPending ? "Signing in…" : "Sign in"}
            </button>
            {login.isError && (
              <p role="alert" className="text-center text-[15px] text-danger">
                {errorMessage(login.error)}
              </p>
            )}
          </form>

          <h2 className="mt-12 text-center text-[15px] text-[#a3aaa5]">
            {api.isDemoData ? "Or look around as" : "Or enter the access code and pick an account"}
          </h2>
          {users.isPending && <LoadingState label="Loading demo accounts" rows={3} />}
          {users.isError && <ErrorState error={users.error} onRetry={() => users.refetch()} />}
          {users.data && (
            <ul className="mt-3 divide-y divide-white/12">
              {users.data.map((user) => (
                <li key={user.email}>
                  <button
                    type="button"
                    disabled={login.isPending}
                    aria-label={`Sign in as ${user.display_name}`}
                    onClick={() => {
                      setEmail(user.email);
                      login.mutate(user.email);
                    }}
                    className="flex min-h-12 w-full items-center justify-between gap-4 text-left transition-colors hover:text-turn focus-visible:outline-turn disabled:opacity-60"
                  >
                    <span className="truncate">{user.display_name}</span>
                    <span className="truncate text-[15px] text-[#a3aaa5]">{user.roles.map(roleLabel).join(", ")}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </main>
  );
}
