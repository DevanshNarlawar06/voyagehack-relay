"use client";

// Three layers: hills, the console, and a canopy of trees in front of it. They move at different speeds,
// which is what makes the screen look as if it stands in the landscape. Drawn by scripts/landing-scene.py.
import Image from "next/image";
import { useCallback, useRef, type ReactNode } from "react";

import { cn } from "@/lib/format";
import { useScrollRect } from "@/lib/use-scroll-rect";

import styles from "./landing.module.css";

export function Hero({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const move = useCallback((rect: DOMRect) => {
    const progress = Math.min(Math.max(-rect.top / rect.height, 0), 1);
    ref.current?.style.setProperty("--s", progress.toFixed(4));
  }, []);
  useScrollRect(ref, move);

  return (
    <section ref={ref} className="relative isolate flex h-[clamp(760px,108svh,1180px)] flex-col overflow-hidden bg-[#0b0c0b] text-white">
      <Image
        src="/landing/hills.webp"
        alt=""
        width={2400}
        height={1488}
        priority
        sizes="(min-width: 768px) 100vw, 220vw"
        className={cn(styles.hills, "absolute inset-0 -z-10 size-full object-cover object-[50%_70%]")}
      />

      {children}

      <div className={cn(styles.screen, "mx-auto mt-[clamp(36px,6vh,64px)] w-[min(1180px,100%-32px)] lg:mt-[clamp(24px,3.6vh,44px)]")}>
        <div className="overflow-hidden rounded-[10px] shadow-[0_40px_120px_rgb(0_0_0/0.6)] ring-1 ring-white/15">
          <Image
            src="/landing/console-home.webp"
            alt="Relay's home screen: seven decisions need you, with a name mismatch due in four hours and a box of work each for hiring and onboarding"
            width={2880}
            height={1800}
            priority
            sizes="(min-width: 640px) 1180px, 190vw"
            className="w-[190%] max-w-none sm:w-full"
          />
        </div>
      </div>

      <Image
        src="/landing/trees.webp"
        alt=""
        width={2400}
        height={816}
        priority
        sizes="(min-width: 768px) 100vw, 260vw"
        className={cn(styles.canopy, "pointer-events-none absolute left-1/2 h-auto w-[max(100%,1080px)] max-w-none")}
      />
      <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-[15%] bg-linear-to-t from-[#0b0c0b] from-15% to-transparent" />
    </section>
  );
}
