"use client";

// The top of the welcome page: Diya's desk fills up as the agents work, then waits for a person.
import Image from "next/image";
import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import { cn } from "@/lib/format";

import styles from "./welcome-desk.module.css";

const STEP_MS = 1050;
const ASK = 6;
const READY = 7;

// One line per stage. `night` is how much of the night picture shows over the morning one.
const STAGES = [
  { who: "folio", line: "Folio is reading her documents", night: 1 },
  { who: "dispatch", line: "Dispatch is issuing her access card", night: 0.92 },
  { who: "dispatch", line: "Dispatch is creating her email", night: 0.8 },
  { who: "dispatch", line: "Dispatch is setting up payroll", night: 0.66 },
  { who: "gauge", line: "Gauge is finding her a buddy", night: 0.5 },
  { who: "quill", line: "Quill is writing the welcome note", night: 0.34 },
  { who: "laptop", line: "The laptop needs your yes", night: 0.2 },
  { who: "laptop", line: "Diya is ready for day one", night: 0 },
] as const;

interface DeskObject {
  file: string;
  alt: string;
  from: number;
  x: number;
  y: number;
  w: number;
  h: number;
  /** Where it sits on a phone, when that differs. */
  phone?: { x: number; y?: number };
}

// In drawing order: later ones are in front.
const BEHIND: DeskObject[] = [
  { file: "plant", alt: "", from: 0, x: 1780, y: 325, w: 270, h: 430 },
  { file: "folder", alt: "A folder with Diya's offer letter", from: 0, x: 560, y: 470, w: 300, h: 290, phone: { x: 855 } },
  { file: "access-card", alt: "Diya's access card", from: 1, x: 805, y: 335, w: 200, h: 355, phone: { x: 873, y: 265 } },
  { file: "payslip", alt: "Diya's payslip, pinned to the wall", from: 3, x: 1435, y: 340, w: 175, h: 225, phone: { x: 1478, y: 285 } },
  { file: "welcome-card", alt: "A card that says Welcome, from all of us", from: 5, x: 1590, y: 550, w: 250, h: 205, phone: { x: 1452 } },
  { file: "phone", alt: "A phone that says: your email is ready", from: 2, x: 920, y: 485, w: 220, h: 270, phone: { x: 845 } },
];
const IN_FRONT: DeskObject[] = [
  { file: "laptop", alt: "A laptop that says: Good morning, Diya", from: READY, x: 1050, y: 440, w: 480, h: 325 },
  { file: "mug", alt: "A mug of coffee", from: 4, x: 1460, y: 580, w: 210, h: 185, phone: { x: 973 } },
];

function place(x: number, y: number, phone?: DeskObject["phone"]): CSSProperties {
  return {
    "--x": `${x}px`,
    "--y": `${y}px`,
    ...(phone && { "--px": `${phone.x}px` }),
    ...(phone?.y !== undefined && { "--py": `${phone.y}px` }),
  } as CSSProperties;
}

/** The moving desk. `children` is the header and headline that sit on the wall above it. */
export function WelcomeDesk({ children }: { children: ReactNode }) {
  const [stage, setStage] = useState(0);
  const timer = useRef<ReturnType<typeof setInterval>>(undefined);
  const status = useRef<HTMLParagraphElement>(null);

  const play = useCallback(() => {
    clearInterval(timer.current);
    // Without motion, go straight to the question.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setStage(ASK);
      return;
    }
    let next = 0;
    setStage(next);
    timer.current = setInterval(() => {
      next += 1;
      setStage(next);
      if (next >= ASK) clearInterval(timer.current);
    }, STEP_MS);
  }, []);

  useEffect(() => {
    play();
    return () => clearInterval(timer.current);
  }, [play]);

  function approve() {
    setStage(READY);
    // The button that had focus is gone, so hand focus to the line that says what happened.
    status.current?.focus();
  }

  const { who, line, night } = STAGES[stage];
  const light = { filter: `brightness(${1 - night * 0.3})` };

  const draw = ({ file, alt, from, x, y, w, h, phone }: DeskObject) => (
    <Image
      key={file}
      src={`/welcome/${file}.webp`}
      alt={alt}
      aria-hidden={stage < from || undefined}
      width={w}
      height={h}
      unoptimized
      priority
      data-shown={stage >= from}
      className={cn(styles.object, file === "plant" && styles.plant)}
      style={{ ...place(x, y, phone), ...light, width: w, height: h }}
    />
  );

  return (
    <section className={styles.scene} data-night={night > 0.6} aria-label="How Relay gets a new joiner ready">
      <div className={styles.top}>
        <div className={styles.stage}>
          <Image src="/welcome/desk-day.webp" alt="" width={2560} height={800} unoptimized priority className={styles.plate} />
          <Image
            src="/welcome/desk-night.webp"
            alt=""
            width={2560}
            height={800}
            unoptimized
            priority
            className={styles.plate}
            style={{ opacity: night }}
          />
          {BEHIND.map(draw)}
          {stage === ASK && (
            <div className={styles.turn}>
              <p className={styles.turnTitle}>Your turn</p>
              <p className="mt-3">
                Laptop, ₹2,10,000.
                <br />
                ₹60,000 over the limit.
              </p>
              <button type="button" onClick={approve} className={styles.approve}>
                Approve it
              </button>
            </div>
          )}
          {IN_FRONT.map(draw)}
          <div className={styles.object} data-shown={stage >= 4} aria-hidden style={place(1500, 520, { x: 1013 })}>
            <svg width="90" height="110" viewBox="0 0 90 110" className={styles.steam}>
              <path
                d="M34 104c-18-26 16-40 0-70M56 104c-16-24 18-44 2-78"
                fill="none"
                stroke="#fff"
                strokeWidth="7"
                opacity=".7"
              />
            </svg>
          </div>
        </div>
        <div className="relative mx-auto max-w-[1440px] px-5 sm:px-10 lg:px-14">{children}</div>
      </div>

      <div className="relative bg-sidebar">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-5 px-5 py-2.5 sm:px-10 lg:px-14">
          <div className="flex min-w-0 items-center gap-3">
            <Image src={`/welcome/${who}.webp`} alt="" width={60} height={60} unoptimized className="size-[60px] shrink-0 object-contain" />
            <p
              ref={status}
              tabIndex={-1}
              data-testid="desk-status"
              // Only the two lines that matter are read out, not every step of the animation.
              aria-live={stage >= ASK ? "polite" : "off"}
              className="text-lg leading-snug font-semibold outline-none"
            >
              {line}
            </p>
          </div>
          <button
            type="button"
            onClick={play}
            className="min-h-11 shrink-0 rounded-lg border border-sidebar-muted/60 px-4 font-semibold hover:bg-sidebar-active"
          >
            Play again
          </button>
        </div>
      </div>
    </section>
  );
}
