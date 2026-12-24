"use client";

import { useCallback, useRef, type CSSProperties } from "react";

import { useScrollRect } from "@/lib/use-scroll-rect";

import styles from "./landing.module.css";

/** A sentence whose words darken one after another as it is scrolled through. */
export function Statement({ children, className }: { children: string; className?: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  const move = useCallback((rect: DOMRect, height: number) => {
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Starts when the top is 85% down the screen, ends when the bottom reaches the middle.
    const progress = (height * 0.85 - rect.top) / (rect.height + height * 0.35);
    ref.current?.style.setProperty("--p", still ? "1" : Math.min(Math.max(progress, 0), 1).toFixed(4));
  }, []);
  useScrollRect(ref, move);

  const words = children.split(" ");
  return (
    <p ref={ref} className={className} style={{ "--n": words.length } as CSSProperties}>
      {words.map((word, i) => (
        <span key={i} className={styles.word} style={{ "--i": i } as CSSProperties}>
          {word}{" "}
        </span>
      ))}
    </p>
  );
}
