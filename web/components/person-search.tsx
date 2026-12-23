"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { inputStyles } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, humanize } from "@/lib/format";
import { STAGES } from "@/lib/hiring";

const SHOWN = 6;

interface Hit {
  href: string;
  name: string;
  detail: string;
  score?: number | null;
}

/** Find anyone by name, or an applicant by something in their resume. */
export function PersonSearch() {
  const { hasRole } = useAuth();
  const router = useRouter();
  const box = useRef<HTMLFormElement>(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const isHr = hasRole("hr_admin", "hr_ops");
  const allowed = isHr || hasRole("manager");

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 200);
    return () => clearTimeout(timer);
  }, [text]);

  useEffect(() => {
    const away = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, []);

  const searching = allowed && query.length > 1;
  const applicants = useQuery({
    queryKey: ["applicants", "search", query],
    queryFn: () => api.applicants(undefined, query),
    enabled: searching,
    placeholderData: keepPreviousData,
    retry: false,
  });
  const employees = useQuery({
    queryKey: ["employees"],
    queryFn: () => api.employees(),
    enabled: searching && isHr,
    retry: false,
  });
  if (!allowed) return null;

  const words = query.toLowerCase().split(/\s+/);
  const hits: Hit[] = [
    ...(applicants.data ?? []).map((row) => ({
      href: `/hiring/${row.ref}`,
      name: row.name,
      detail: `Applied for ${row.job_title}. ${STAGES[row.stage].label}`,
      score: row.score,
    })),
    ...(employees.data ?? [])
      .filter((row) => {
        const about = [row.full_name, row.role_title, row.department, row.employee_code].join(" ").toLowerCase();
        return words.every((word) => about.includes(word));
      })
      .map((row) => ({
        href: `/employees?person=${row.id}`,
        name: row.full_name,
        detail: [row.role_title, humanize(row.state)].filter(Boolean).join(". "),
      })),
  ].slice(0, SHOWN);
  const showing = open && searching && text.trim().length > 1;
  const close = () => {
    setOpen(false);
    setText("");
  };

  return (
    <form
      ref={box}
      role="search"
      className="relative mb-7 max-w-xl"
      onSubmit={(event) => {
        event.preventDefault();
        if (showing && hits[0]) {
          router.push(hits[0].href);
          close();
        }
      }}
      onKeyDown={(event) => event.key === "Escape" && setOpen(false)}
    >
      <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <input
        type="search"
        autoComplete="off"
        aria-label="Search people"
        placeholder={isHr ? "Search a person, or a skill like Salesforce" : "Search your applicants, or a skill"}
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(event) => {
          setText(event.target.value);
          setOpen(true);
        }}
        className={cn(inputStyles, "h-11 w-full pr-3 pl-10")}
      />
      {showing && (
        <ul aria-label="People found" className="absolute inset-x-0 top-12 z-20 rounded-lg border border-border bg-surface p-1 shadow-xl">
          {hits.map((hit) => (
            <li key={hit.href}>
              <Link href={hit.href} onClick={close} className="flex items-center justify-between gap-3 rounded-md px-3 py-2.5 hover:bg-muted">
                <span className="min-w-0">
                  <span className="block font-semibold">{hit.name}</span>
                  <span className="block truncate text-[13px] text-muted-foreground">{hit.detail}</span>
                </span>
                {typeof hit.score === "number" && (
                  <span className="font-serif text-2xl leading-none">
                    <span className="sr-only">Score </span>
                    {hit.score}
                  </span>
                )}
              </Link>
            </li>
          ))}
          {hits.length === 0 && (
            <li className="px-3 py-2.5 text-sm text-muted-foreground" role="status">
              {applicants.isFetching ? "Searching" : "Nobody found. Try a name, a job or a skill."}
            </li>
          )}
        </ul>
      )}
    </form>
  );
}
