"use client";

import {
  Activity,
  Boxes,
  ChartNoAxesColumn,
  FileLock,
  House,
  Inbox,
  LogOut,
  Menu,
  MessageCircle,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  UserPlus,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, initials, roleLabel } from "@/lib/format";
import { useTasks } from "@/lib/use-tasks";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
}

const WORK: NavItem[] = [
  { href: "/", label: "Home", icon: House },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/runs", label: "Runs", icon: Activity },
];

const NAV_GROUPS: { label: string | null; items: NavItem[] }[] = [
  { label: null, items: [...WORK, { href: "/chat", label: "Ask Relay", icon: MessageCircle }] },
  {
    label: "People",
    items: [
      { href: "/hires", label: "New hires", icon: UserPlus },
      { href: "/employees", label: "Employees", icon: Users },
      { href: "/data-requests", label: "Data requests", icon: FileLock },
    ],
  },
  {
    label: "Governance",
    items: [
      { href: "/policies", label: "Policies", icon: ScrollText },
      { href: "/controls", label: "Controls", icon: SlidersHorizontal },
      { href: "/audit", label: "Audit", icon: ShieldCheck },
      { href: "/registry", label: "Registry", icon: Boxes },
      { href: "/insights", label: "Insights", icon: ChartNoAxesColumn },
    ],
  },
];

// Phones keep the everyday pages in the bar; the rest open from "More".
const TABS: NavItem[] = [...WORK, { href: "/employees", label: "Employees", icon: Users }];

const isActive = (pathname: string, href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

function Count({ value, className }: { value: number; className?: string }) {
  if (value === 0) return null;
  return (
    <span className={cn("min-w-5 rounded-full bg-turn px-1.5 text-center text-xs leading-5 font-bold text-turn-foreground", className)}>
      {value}
      <span className="sr-only"> waiting for you</span>
    </span>
  );
}

function NavLinks({ pathname, inboxCount, onNavigate }: { pathname: string; inboxCount: number; onNavigate?: () => void }) {
  return NAV_GROUPS.map((group) => (
    <div key={group.label ?? "work"} className="flex flex-col gap-0.5">
      {group.label && <p className="px-3 pb-1 text-[13px] text-sidebar-muted">{group.label}</p>}
      {group.items.map(({ href, label, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-sm whitespace-nowrap text-sidebar-foreground transition-colors pointer-coarse:min-h-11",
              active ? "bg-turn font-semibold text-turn-foreground" : "hover:bg-sidebar-active",
            )}
          >
            <Icon className="size-[18px] shrink-0" strokeWidth={1.8} aria-hidden />
            {label}
            {href === "/inbox" && (
              <Count value={inboxCount} className={cn("ml-auto", active && "bg-turn-foreground text-turn")} />
            )}
          </Link>
        );
      })}
    </div>
  ));
}

function DemoNote({ className }: { className?: string }) {
  if (!api.isDemoData) return null;
  return (
    <span
      role="note"
      title="Demo data: these numbers are invented for building the screens, not measured from runs."
      className={cn("rounded-full border border-sidebar-muted/40 px-2 py-0.5 text-xs whitespace-nowrap text-sidebar-muted", className)}
    >
      Demo data
    </span>
  );
}

const ICON_BUTTON =
  "grid size-9 shrink-0 place-items-center rounded-md text-sidebar-muted hover:bg-sidebar-active hover:text-sidebar-foreground pointer-coarse:size-11";

export function Shell({ children }: { children: ReactNode }) {
  const { session, signOut } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const more = useRef<HTMLDialogElement>(null);
  const roles = session?.user.roles ?? [];
  const inboxCount = useTasks().mine.length;

  useEffect(() => {
    if (session === null) router.replace("/welcome");
  }, [session, router]);

  if (!session) {
    return (
      <div className="p-8" role="status" aria-label="Checking your session">
        <Skeleton className="h-8 w-48" />
      </div>
    );
  }

  const user = (
    <div className="flex items-center gap-2.5">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-sidebar-active text-xs font-semibold" aria-hidden>
        {initials(session.user.display_name)}
      </span>
      <div className="min-w-0 flex-1 text-[13px] leading-snug">
        <p className="truncate font-semibold">{session.user.display_name}</p>
        <p className="text-sidebar-muted">{roles.map(roleLabel).join(", ")}</p>
      </div>
      <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out" className={ICON_BUTTON}>
        <LogOut className="size-[18px]" aria-hidden />
      </button>
    </div>
  );
  const closeMore = () => more.current?.close();

  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-turn px-4 py-2 font-semibold text-turn-foreground focus:not-sr-only focus:absolute focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      <header className="flex items-center gap-2 bg-sidebar py-2 pr-2 pl-4 text-sidebar-foreground md:hidden">
        <Logo onDark className="text-xl text-white" />
        <DemoNote className="ml-1" />
        <ThemeToggle className={cn(ICON_BUTTON, "ml-auto")} />
      </header>

      <aside className="hidden w-60 shrink-0 flex-col bg-sidebar text-sidebar-foreground md:sticky md:top-0 md:flex md:h-dvh">
        <div className="flex items-center justify-between gap-2 px-6 pt-6 pb-5">
          <Logo onDark className="text-white" />
          <DemoNote />
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 py-1">
          <NavLinks pathname={pathname} inboxCount={inboxCount} />
        </nav>
        <div className="border-t border-sidebar-border px-3 pt-2 pb-3">
          <ThemeToggle
            showLabel
            className="mb-2 flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm text-sidebar-muted hover:bg-sidebar-active hover:text-sidebar-foreground"
          />
          <div className="pl-3">{user}</div>
        </div>
      </aside>

      <div className="min-w-0 flex-1 pb-20 md:pb-0">
        <main id="content" className="mx-auto max-w-6xl px-4 py-6 md:px-9 md:py-8">
          {children}
        </main>
      </div>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 flex border-t border-border bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {TABS.map(({ href, label, icon: Icon }) => {
          const active = isActive(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "relative flex min-h-15 flex-1 flex-col items-center justify-center gap-1 text-xs",
                active ? "font-semibold text-accent" : "text-muted-foreground",
              )}
            >
              <Icon className="size-[22px]" strokeWidth={active ? 2.2 : 1.8} aria-hidden />
              {label}
              {href === "/inbox" && <Count value={inboxCount} className="absolute top-1 left-1/2 ml-1.5 min-w-4.5 px-1 leading-4.5" />}
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => more.current?.showModal()}
          className="flex min-h-15 flex-1 flex-col items-center justify-center gap-1 text-xs text-muted-foreground"
        >
          <Menu className="size-[22px]" strokeWidth={1.8} aria-hidden />
          More
        </button>
      </nav>

      <dialog
        ref={more}
        aria-label="All pages"
        onClick={(event) => event.target === event.currentTarget && closeMore()}
        className="mt-auto mb-0 max-h-[88dvh] w-full max-w-none rounded-t-xl bg-sidebar text-sidebar-foreground backdrop:bg-black/50 md:hidden"
      >
        <div className="flex flex-col gap-5 p-4">
          <div className="flex items-center justify-between">
            <h2 className="px-3 text-lg font-semibold">All pages</h2>
            <button type="button" onClick={closeMore} aria-label="Close" className={ICON_BUTTON}>
              <X className="size-5" aria-hidden />
            </button>
          </div>
          <nav aria-label="All pages" className="flex flex-col gap-5">
            <NavLinks pathname={pathname} inboxCount={inboxCount} onNavigate={closeMore} />
          </nav>
          <div className="border-t border-sidebar-border px-3 pt-4">{user}</div>
        </div>
      </dialog>
    </div>
  );
}
