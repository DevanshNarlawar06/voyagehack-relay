import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";

import { AgentsStage } from "@/components/landing/agents-stage";
import { DecisionCard } from "@/components/landing/decision-card";
import { Film } from "@/components/landing/film";
import { FlutedGlass } from "@/components/landing/fluted-glass";
import { Hero } from "@/components/landing/hero";
import styles from "@/components/landing/landing.module.css";
import { Statement } from "@/components/landing/statement";
import { Logo } from "@/components/logo";
import { cn } from "@/lib/format";

// The landing page. Its colours are its own and stay the same in light and dark mode.

export const metadata: Metadata = {
  title: "Relay: stop chasing, just decide",
  description: "Relay runs hiring, onboarding and exits from start to finish, and stops only when a decision is yours.",
};

const CONTROL = [
  { title: "Some calls are never automated", text: "Offers, probation, resignations and final settlements go to a named person. No setting can switch that off." },
  { title: "Nothing happens off the record", text: "Every action is logged with who took it and the rule that allowed it. Change an old entry and it shows." },
  { title: "One switch stops everything", text: "Pause a single workflow or all of them. The agents check before every step they take." },
];

const HEADING = "font-serif text-[clamp(34px,4.2vw,60px)] leading-[1.04] tracking-[-0.03em]";
const LIGHT = "inline-flex min-h-11 items-center rounded-md bg-white px-5 text-[15px] font-semibold text-[#0b0c0b] transition-colors hover:bg-turn focus-visible:outline-turn";

export default function WelcomePage() {
  return (
    <main className="overflow-x-clip bg-white text-base text-[#0b0c0b] [color-scheme:light]">
      <Hero>
        <header className="mx-auto flex h-[72px] w-[min(1200px,100%-2*clamp(16px,4vw,56px))] shrink-0 items-center justify-between">
          <Logo className="text-[32px]" />
          <nav aria-label="Page" className="flex items-center gap-7 text-[15px]">
            <a href="#film" className="hidden min-h-11 items-center hover:underline sm:inline-flex">Film</a>
            <a href="#agents" className="hidden min-h-11 items-center hover:underline sm:inline-flex">Agents</a>
            <a href="#control" className="hidden min-h-11 items-center hover:underline sm:inline-flex">Control</a>
            <Link href="/login" className="inline-flex min-h-11 items-center font-semibold hover:underline">Sign in</Link>
          </nav>
        </header>

        <div className="px-5 pt-[clamp(28px,6vh,72px)] text-center lg:pt-[clamp(12px,2.6vh,36px)]">
          <h1 className="justify-center gap-x-[0.24em] text-[clamp(44px,5.2vw,80px)] leading-[0.98] tracking-[-0.035em] lg:flex">
            <span className={styles.line}><span>Stop chasing.</span></span>
            <span className={styles.line}><span>Just decide.</span></span>
          </h1>
          <div className={styles.after}>
            <p className="mx-auto mt-5 max-w-[27em] leading-snug lg:mt-3 lg:max-w-none text-white/80">
              Relay runs hiring, onboarding and exits from start to finish. It stops only when a decision is yours.
            </p>
            <Link href="/login" className={cn(LIGHT, "mt-6 lg:mt-5")}>Try the demo</Link>
          </div>
        </div>
      </Hero>

      <section id="film" className="bg-[#0b0c0b] text-white">
        <div className="mx-auto w-[min(1040px,100%-2*clamp(16px,4vw,56px))] pt-[clamp(56px,9vh,100px)] pb-[clamp(88px,15vh,160px)]">
          <Film />
        </div>
      </section>

      <div className={styles.frame}>
        <section className="grid items-center gap-x-16 gap-y-14 px-5 py-[clamp(88px,15vh,160px)] sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,420px)]">
          <Statement className="max-w-[17em] font-serif text-[clamp(28px,3.2vw,44px)] leading-[1.16] tracking-[-0.02em]">
            Someone accepts your offer. Relay collects their documents, checks every name and date, orders the laptop, sets up payroll and plans day one. You never send a follow-up.
          </Statement>
          <Image
            src="/landing/chasing.webp"
            alt="Four people around one desk, two of them on the phone, all waiting on something"
            width={736}
            height={920}
            sizes="(min-width: 1024px) 420px, 100vw"
            className="w-full rounded-[10px] max-lg:max-w-[420px]"
          />
        </section>

        <figure className="border-t border-[#dfe2dd]">
          <div className="grid grid-cols-[clamp(12px,5vw,72px)_minmax(0,1fr)_clamp(12px,5vw,72px)]">
            <div aria-hidden className={cn(styles.hatch, "border-r border-[#dfe2dd]")} />
            <div className="overflow-hidden">
              <Image
                src="/landing/console-run.webp"
                alt="Diya Kapoor's onboarding in Relay: 15 of 19 steps done, with one laptop order waiting for approval"
                width={2880}
                height={1800}
                sizes="(min-width: 1200px) 1060px, 200vw"
                className="w-[200%] max-w-none sm:w-full"
              />
            </div>
            <div aria-hidden className={cn(styles.hatch, "border-l border-[#dfe2dd]")} />
          </div>
          <figcaption className="border-t border-[#dfe2dd] px-5 py-5 text-[15px] text-[#4b504c] sm:px-8">
            One onboarding, on one page. IT, Admin and Finance move at the same time, and the one thing holding it up is an approval.
          </figcaption>
        </figure>
      </div>

      <section id="agents" className="bg-[#0b0c0b] text-white">
        <div className="mx-auto w-[min(1200px,100%-2*clamp(16px,4vw,56px))] pt-[clamp(96px,18vh,190px)] pb-[clamp(60px,12vh,140px)]">
          <h2 className={HEADING}>
            Five agents. <span className="block text-white/45">One job each.</span>
          </h2>
          <p className="mt-8 max-w-[30em] leading-snug text-white/70 lg:text-lg">
            Each one sees only what its own job needs, so a first impression in one place can’t colour the next.
          </p>
        </div>
        <AgentsStage />
      </section>

      <div className={styles.frame}>
        <section className="grid lg:grid-cols-2">
          <div className="px-5 py-[clamp(96px,18vh,200px)] sm:px-8 lg:self-center">
            <h2 className={HEADING}>
              Then it stops, <span className="block text-[#8d938e]">and asks you.</span>
            </h2>
            <p className="mt-8 max-w-[25em] leading-snug text-[#4b504c] lg:text-lg">
              You get the question, the facts side by side and the deadline. Go on, this one is yours.
            </p>
          </div>
          <div className="relative isolate grid min-h-[min(640px,80vh)] place-items-center overflow-hidden border-[#dfe2dd] px-4 py-16 max-lg:border-t sm:px-10 lg:border-l">
            <FlutedGlass level={0.3} className="-z-10" />
            <DecisionCard />
          </div>
        </section>

        <div aria-hidden className={cn(styles.hatch, "h-8 border-y border-[#dfe2dd]")} />

        <section id="control">
          <div className="grid items-center gap-x-16 gap-y-14 px-5 py-[clamp(88px,15vh,160px)] sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,420px)]">
            <h2 className={HEADING}>
              You can check <span className="block text-[#8d938e]">all of it.</span>
            </h2>
            <Image
              src="/landing/focus.webp"
              alt="One person working calmly at a computer while blurred figures move around them"
              width={1000}
              height={1327}
              sizes="(min-width: 1024px) 420px, 100vw"
              className="aspect-4/5 w-full rounded-[10px] object-cover object-bottom max-lg:max-w-[420px]"
            />
          </div>
          <div className="grid border-t border-[#dfe2dd] md:grid-cols-3">
            {CONTROL.map(({ title, text }) => (
              <div key={title} className="border-[#dfe2dd] px-5 pt-8 pb-14 not-last:max-md:border-b sm:px-8 md:not-last:border-r lg:pt-10 lg:pb-24">
                <h3 className="max-w-[11em] text-xl leading-tight font-medium tracking-[-0.01em] lg:text-[22px]">{title}</h3>
                <p className="mt-4 max-w-[24em] leading-normal text-[#4b504c]">{text}</p>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="relative isolate overflow-hidden text-white">
        <FlutedGlass level={0.86} className="-z-10" />
        <div className="mx-auto flex min-h-[min(720px,86svh)] w-[min(1200px,100%-2*clamp(16px,4vw,56px))] flex-col justify-end pt-60">
          <div className="flex flex-wrap items-end justify-between gap-8 pb-12">
            <p className="font-serif text-[clamp(46px,6.6vw,96px)] leading-[0.96] tracking-[-0.045em]">
              The rest <span className="block">is handled.</span>
            </p>
            <Link href="/login" className={LIGHT}>Open Relay</Link>
          </div>
          <footer className="flex items-center justify-between border-t border-white/20 py-6 text-[15px]">
            <Logo className="text-[28px]" />
            <div className="flex gap-7">
              <a href="#agents" className="inline-flex min-h-11 items-center hover:underline">Agents</a>
              <a href="#control" className="inline-flex min-h-11 items-center hover:underline">Control</a>
              <Link href="/login" className="inline-flex min-h-11 items-center hover:underline">Sign in</Link>
            </div>
          </footer>
        </div>
      </section>
    </main>
  );
}
