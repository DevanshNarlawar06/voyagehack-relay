"use client";

import {
  Activity,
  Boxes,
  BriefcaseBusiness,
  Building2,
  ChartNoAxesColumn,
  ChevronDown,
  FileLock,
  FileUp,
  FileUser,
  House,
  KeyRound,
  Inbox,
  LogOut,
  Menu,
  MessageCircle,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  Smartphone,
  Sparkle,
  UserPlus,
  Users,
  Waypoints,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { Logo } from "@/components/logo";
import { PersonSearch } from "@/components/person-search";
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
  /** Roles that can open the page, when not everyone can. The API still decides. */
  roles?: string[];
}

const HR = ["hr_admin", "hr_ops"];
// Everyone but auditors and developers, who have nothing to ask or decide in a chat app.
const CHAT_USERS = [
  ...HR,
  "manager",
  "employee",
  "new_joiner",
  "approver_offer",
  "approver_it_spend",
  "approver_finance",
  "it_ops",
  "admin_ops",
  "finance_ops",
];

const HOME: NavItem = { href: "/", label: "Home", icon: House };
const INBOX: NavItem = { href: "/inbox", label: "Inbox", icon: Inbox };
const HIRING: NavItem = { href: "/hiring", label: "Hiring", icon: BriefcaseBusiness, roles: [...HR, "manager"] };
const WORKFLOWS: NavItem = { href: "/workflows", label: "Workflows", icon: Waypoints, roles: HR };

// Everyday pages stay in view. The rest is one click away, so it does not get in HR's way.
const NAV_GROUPS: { label: string | null; items: NavItem[]; folded?: boolean }[] = [
  {
    label: null,
    items: [HOME, INBOX, { href: "/chat", label: "Ask Relay", icon: MessageCircle }],
  },
  {
    label: "People",
    items: [
      HIRING,
      { href: "/hires", label: "New hires", icon: UserPlus },
      { href: "/employees", label: "Employees", icon: Users },
    ],
  },
  {
    label: "How work gets done",
    items: [WORKFLOWS, { href: "/agents", label: "Agents", icon: Sparkle, roles: HR }],
  },
  {
    label: "More pages",
    folded: true,
    items: [
      { href: "/company", label: "Company", icon: Building2 },
      { href: "/chat-apps", label: "Chat apps", icon: Smartphone, roles: CHAT_USERS },
      { href: "/data-requests", label: "Data requests", icon: FileLock },
      { href: "/runs", label: "Runs", icon: Activity },
      { href: "/insights", label: "Insights", icon: ChartNoAxesColumn },
      { href: "/policies", label: "Policies", icon: ScrollText },
      { href: "/controls", label: "Controls", icon: SlidersHorizontal },
      { href: "/audit", label: "Audit", icon: ShieldCheck },
      { href: "/registry", label: "Registry", icon: Boxes },
    ],
  },
];

// People whose work is one thing see only that. The API still decides what each of them can open.
const IMPORT: NavItem = { href: "/import", label: "Import people", icon: FileUp };
const TEAM: NavItem = { href: "/team", label: "People with access", icon: KeyRound };
const ASK: NavItem = { href: "/chat", label: "Ask Relay", icon: MessageCircle };
const MY_DATA: NavItem = { href: "/data-requests", label: "My data", icon: FileUser };
const ONLY: Record<string, NavItem[]> = { owner: [HOME, IMPORT, TEAM], new_joiner: [HOME, ASK], employee: [HOME, ASK, MY_DATA] };

/** The short menu for someone with a single role that has one, or undefined for everyone else. */
const onlyFor = (roles: string[]): NavItem[] | undefined => (roles.length === 1 ? ONLY[roles[0]] : undefined);

const groupsFor = (roles: string[]) => {
  const only = onlyFor(roles);
  if (only) return [{ label: null, items: only, folded: false }];
  const setup = roles.includes("owner") ? [IMPORT, TEAM] : roles.includes("developer") ? [TEAM] : [];
  const extra = setup.length ? [{ label: "Company setup", items: setup, folded: false }] : [];
  return [...NAV_GROUPS, ...extra];
};

// Phones keep the everyday pages in the bar; the rest open from "More".
const TABS: NavItem[] = [HOME, INBOX, HIRING, WORKFLOWS];

const isActive = (pathname: string, href: string) => pathname === href || (href !== "/" && pathname.startsWith(`${href}/`));

function Count({ value, className }: { value: number; className?: string }) {
  if (value === 0) return null;
  return (
    <span className={cn("min-w-5 rounded-full bg-turn px-1.5 text-center text-xs leading-5 font-bold text-turn-foreground", className)}>
      {value}
      <span className="sr-only"> waiting for you</span>
    </span>
  );
}

const canOpen = (item: NavItem, roles: string[]) => !item.roles || item.roles.some((role) => roles.includes(role));

function NavLinks({ pathname, roles, inboxCount, onNavigate }: { pathname: string; roles: string[]; inboxCount: number; onNavigate?: () => void }) {
  const links = (items: NavItem[]) =>
    items.filter((item) => canOpen(item, roles)).map(({ href, label, icon: Icon }) => {
      const active = isActive(pathname, href);
      return (
        <Link
          key={href}
          href={href}
          onClick={onNavigate}
          aria-current={active ? "page" : undefined}
          className={cn(
            "flex items-center gap-3 rounded-md px-3 py-2 text-[15px] whitespace-nowrap transition-colors pointer-coarse:min-h-11",
            active ? "bg-sidebar-active font-semibold text-sidebar-foreground" : "text-sidebar-muted hover:text-sidebar-foreground",
          )}
        >
          <Icon className="size-[18px] shrink-0" strokeWidth={1.7} aria-hidden />
          {label}
          {href === "/inbox" && <Count value={inboxCount} className="ml-auto" />}
        </Link>
      );
    });
  // A role that can open nothing in a group does not see its heading.
  return groupsFor(roles).filter((group) => group.items.some((item) => canOpen(item, roles))).map((group) =>
    group.folded ? (
      <details key={group.label} open={group.items.some((item) => isActive(pathname, item.href)) || undefined} className="group">
        <summary className="flex list-none items-center justify-between rounded-md px-3 py-1.5 text-[13px] text-sidebar-muted hover:text-sidebar-foreground pointer-coarse:min-h-11 [&::-webkit-details-marker]:hidden">
          {group.label}
          <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <div className="flex flex-col gap-0.5">{links(group.items)}</div>
      </details>
    ) : (
      <div key={group.label ?? "work"} className="flex flex-col gap-0.5">
        {group.label && <p className="px-3 pb-1 text-[13px] text-sidebar-muted">{group.label}</p>}
        {links(group.items)}
      </div>
    ),
  );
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
        <Logo className="text-[28px] text-white" />
        <DemoNote className="ml-1" />
        <ThemeToggle className={cn(ICON_BUTTON, "ml-auto")} />
      </header>

      <aside className="hidden w-60 shrink-0 flex-col bg-sidebar text-sidebar-foreground border-r border-sidebar-border md:sticky md:top-0 md:flex md:h-dvh">
        <div className="flex items-center justify-between gap-2 px-6 pt-6 pb-5">
          <Logo className="text-white" />
          <DemoNote />
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 py-1">
          <NavLinks pathname={pathname} roles={roles} inboxCount={inboxCount} />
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
        <main id="content" className="mx-auto max-w-[1280px] px-4 py-6 md:px-9 md:py-7">
          {!onlyFor(roles) && <PersonSearch />}
          {children}
        </main>
      </div>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 flex border-t border-border bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {(onlyFor(roles) ?? TABS).filter((item) => canOpen(item, roles)).map(({ href, label, icon: Icon }) => {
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
            <NavLinks pathname={pathname} roles={roles} inboxCount={inboxCount} onNavigate={closeMore} />
          </nav>
          <div className="border-t border-sidebar-border px-3 pt-4">{user}</div>
        </div>
      </dialog>
    </div>
  );
}
