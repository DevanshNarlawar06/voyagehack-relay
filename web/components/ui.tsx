// Small shadcn-style primitives, plus the empty, loading and error states every screen needs.
"use client";

import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";
import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

import { errorMessage } from "@/lib/api";
import { cn, initials } from "@/lib/format";

export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-md text-sm font-semibold whitespace-nowrap transition-colors duration-150 disabled:pointer-events-none disabled:opacity-50 pointer-coarse:min-h-11",
  {
    variants: {
      variant: {
        primary: "bg-accent text-accent-foreground hover:bg-accent/90",
        secondary: "border border-border bg-surface hover:border-accent/40 hover:bg-muted",
        danger: "bg-danger text-danger-foreground hover:bg-danger/90",
        ghost: "text-muted-foreground hover:bg-muted hover:text-foreground",
      },
      size: { sm: "h-9 px-3.5", md: "h-10 px-4" },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

/** One look for every text box, select and textarea. Add a height or padding where it is used. */
export const inputStyles =
  "rounded-md border border-border bg-surface text-sm placeholder:text-muted-foreground pointer-coarse:min-h-11 pointer-coarse:text-base";

export function Button({
  className,
  variant,
  size,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>) {
  return <button type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-xl border border-border bg-surface",
        className,
      )}
      {...props}
    />
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 className="text-[34px] leading-[1.05] md:text-[44px]">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-[15px] text-muted-foreground">{description}</p>}
      </div>
      {actions}
    </header>
  );
}

const badgeTones = {
  neutral: "bg-border/70 text-foreground",
  accent: "bg-agent-tint text-agent-ink",
  turn: "bg-turn-tint text-turn-ink",
  mine: "bg-turn text-turn-foreground",
  good: "bg-good/12 text-good",
  warn: "bg-warn/12 text-warn",
  bad: "bg-danger/10 text-danger",
} as const;

export type Tone = keyof typeof badgeTones;

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs leading-5 font-semibold whitespace-nowrap",
        badgeTones[tone],
      )}
    >
      {children}
    </span>
  );
}

/** Initials in a circle. Decorative: the name is always written next to it. */
export function Avatar({ name, turn, className }: { name: string; turn?: boolean; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-full text-xs font-semibold",
        turn ? "bg-turn text-turn-foreground" : "bg-border/80 text-foreground",
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} />;
}

export function LoadingState({ rows = 4, label }: { rows?: number; label: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-12 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <Card className="flex flex-col items-center gap-2 border-dashed px-6 py-14 text-center shadow-none">
      <span className="grid size-10 place-items-center rounded-full bg-muted">
        <Inbox className="size-5 text-muted-foreground" aria-hidden />
      </span>
      <p className="font-medium">{title}</p>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
    </Card>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <Card role="alert" className="flex flex-col items-center gap-3 px-6 py-12 text-center">
      <AlertTriangle className="size-6 text-danger" aria-hidden />
      <div>
        <p className="font-medium">This could not be loaded</p>
        <p className="mt-1 text-sm text-muted-foreground">{errorMessage(error)}</p>
      </div>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <RefreshCw className="size-3.5" aria-hidden />
          Try again
        </Button>
      )}
    </Card>
  );
}
