import { cn } from "@/lib/format";

/** The Relay mark: two batons side by side, the second in lime because it is being handed over. */
export function Logo({ className, onDark = false }: { className?: string; onDark?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2 text-2xl leading-none font-bold tracking-[-0.03em]", className)}>
      <svg viewBox="0 0 24 24" className="size-[1em]" fill="none" strokeWidth={5} strokeLinecap="round" aria-hidden>
        <path d="M4 19 11 5" className={onDark ? "stroke-white" : "stroke-accent"} />
        <path d="M13 19 20 5" className={onDark ? "stroke-turn" : "stroke-[#8fbf1f] dark:stroke-turn"} />
      </svg>
      relay
    </span>
  );
}
