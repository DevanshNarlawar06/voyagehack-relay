import { cn } from "@/lib/format";

/** The Relay wordmark. */
export function Logo({ className }: { className?: string }) {
  return <span className={cn("font-logo text-[34px] leading-none tracking-[-0.01em] italic", className)}>relay</span>;
}
