import Image from "next/image";
import Link from "next/link";

import { Logo } from "@/components/logo";
import { WelcomeDesk } from "@/components/welcome-desk";
import { WelcomeEmails } from "@/components/welcome-emails";
import { cn } from "@/lib/format";

// What a visitor sees before signing in. Its colours are its own and stay the same in light and dark mode.

const AGENTS = [
  { id: "folio", name: "Folio", does: "Reads the documents", picture: "An open book with a page turning", panel: "bg-[#0b5a43] text-white" },
  { id: "gauge", name: "Gauge", does: "Compares the facts", picture: "A brass dial with a moving needle", panel: "bg-[#d9583b] text-[#111]" },
  { id: "quill", name: "Quill", does: "Writes the letters", picture: "A fountain pen writing a letter", panel: "bg-[#f2f7f3] text-[#0b3b2e]" },
  { id: "dispatch", name: "Dispatch", does: "Arranges the kit", picture: "A parcel with Diya's name on it", panel: "bg-[#e9b949] text-[#111]" },
  { id: "tempo", name: "Tempo", does: "Chases the replies", picture: "An alarm clock", panel: "bg-[#12352a] text-white" },
];

export default function WelcomePage() {
  return (
    <main className="min-h-dvh text-[17px]">
      <WelcomeDesk>
        <header className="flex items-center justify-between py-5">
          <Logo className="text-[42px] text-white" />
          <Link href="/login" className="inline-flex min-h-11 items-center font-semibold text-white hover:underline">
            Sign in
          </Link>
        </header>
        <h1 className="mt-5 max-w-[900px] text-[clamp(44px,5.9vw,84px)] leading-none tracking-[-0.025em] text-white lg:mt-8">
          HR work that runs itself. <span className="text-turn">Until it needs you.</span>
        </h1>
        <p className="mt-5 max-w-[520px] text-xl text-[#d3e4da]">Diya starts soon. Watch the agents get her desk ready.</p>
      </WelcomeDesk>

      <WelcomeEmails />

      <section className="bg-sidebar text-white">
        <h2 className="mx-auto max-w-[1440px] px-5 pt-16 pb-10 font-serif text-[clamp(36px,4.8vw,66px)] leading-[1.04] tracking-[-0.02em] sm:px-10 lg:px-14 lg:pt-24">
          Meet the five who do the work
        </h2>
        <ul className="grid grid-cols-2 lg:grid-cols-5">
          {AGENTS.map(({ id, name, does, picture, panel }) => (
            <li key={id} className={cn("overflow-hidden px-5 pt-6 pb-8 last:col-span-2 sm:px-7 lg:last:col-span-1", panel)}>
              {/* The still picture is for people who asked for less motion. */}
              <picture>
                <source media="(prefers-reduced-motion: no-preference)" srcSet={`/welcome/${id}-move.webp`} />
                <Image src={`/welcome/${id}.webp`} alt={picture} width={364} height={364} unoptimized className="-mx-3 w-full max-w-[300px]" />
              </picture>
              <h3 className="font-serif text-[34px] leading-tight sm:text-[40px]">{name}</h3>
              <p className="mt-1">{does}</p>
            </li>
          ))}
        </ul>
      </section>

      <footer className="bg-turn text-turn-foreground">
        <div className="mx-auto max-w-[1440px] px-5 py-12 sm:px-10 lg:px-14 lg:py-20">
          <p className="font-serif text-[clamp(76px,17vw,246px)] leading-[0.86] tracking-[-0.045em]">Your turn</p>
          <div className="mt-11 flex flex-wrap items-center justify-between gap-6">
            <p className="max-w-[620px] text-[22px] leading-snug">
              Hiring, pay, resignations, discipline and final settlements always wait for a person.
            </p>
            <Link
              href="/login"
              className="inline-flex min-h-14 items-center rounded-lg bg-[#111] px-8 font-semibold text-white hover:bg-[#2b2f2c] focus-visible:outline-[#111]"
            >
              Try the demo
            </Link>
          </div>
          <p className="mt-12 text-sm">TBO · VoyageHack 4.0 · synthetic data only</p>
        </div>
      </footer>
    </main>
  );
}
