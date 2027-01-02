"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BriefcaseBusiness, CalendarDays, Check, FileQuestion, FileUp, UserPlus, Users, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useState, type DragEvent } from "react";

import { Badge, Button, Card, EmptyState, PageHeader, buttonVariants, inputStyles } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/format";
import type { ImportCheck, ImportChoices, ImportKind, ImportTable, ImportTotals } from "@/lib/types";

const COUNTED: { key: keyof ImportTotals; one: string; many: string }[] = [
  { key: "employees", one: "employee", many: "employees" },
  { key: "leave_balances", one: "leave balance", many: "leave balances" },
  { key: "new_hires", one: "new hire", many: "new hires" },
  { key: "applicants", one: "applicant", many: "applicants" },
  { key: "sign_ins", one: "manager sign-in", many: "manager sign-ins" },
];

function Totals({ totals }: { totals: ImportTotals }) {
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3 lg:grid-cols-5">
      {COUNTED.filter(({ key }) => totals[key] > 0).map(({ key, one, many }) => (
        <div key={key} className="flex flex-col-reverse justify-end">
          <dt className="text-sm text-muted-foreground">{totals[key] === 1 ? one : many}</dt>
          <dd className="font-serif text-4xl leading-none">{totals[key]}</dd>
        </div>
      ))}
    </dl>
  );
}

function FilePicker({ busy, onFiles }: { busy: boolean; onFiles: (files: File[]) => void }) {
  const [over, setOver] = useState(false);
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    const files = [...event.dataTransfer.files];
    if (files.length && !busy) onFiles(files);
  };
  return (
    <label
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={cn(
        "flex cursor-pointer flex-col items-center gap-3 rounded-xl border border-dashed border-border bg-surface px-6 py-14 text-center transition-colors focus-within:border-accent hover:border-accent/50",
        over && "border-accent bg-muted",
        busy && "pointer-events-none opacity-60",
      )}
    >
      <FileUp aria-hidden className="size-8 text-muted-foreground" />
      <span className="text-lg font-semibold">{busy ? "Checking your files…" : "Drop your files here, or choose them"}</span>
      <span className="max-w-md text-sm text-muted-foreground">
        A ZIP, or any number of Excel and CSV files. Resumes can be PDF or text. Nothing is saved until you have seen the result.
      </span>
      <input
        type="file"
        multiple
        accept=".zip,.csv,.xlsx,.xls,.pdf,.txt"
        className="sr-only"
        aria-label="Files to import"
        disabled={busy}
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          event.target.value = ""; // so the same file can be chosen again after a correction
          if (files.length) onFiles(files);
        }}
      />
    </label>
  );
}

const ICONS: Record<ImportKind, LucideIcon> = {
  employees: Users,
  leave: CalendarDays,
  new_hires: UserPlus,
  applicants: BriefcaseBusiness,
};

const isStuck = (table: ImportTable) => table.kind === null || table.missing.length > 0;

/** The one thing worth knowing about a closed box. */
function restingLine(table: ImportTable): { text: string; urgent: boolean } {
  if (isStuck(table)) return { text: "Needs your help", urgent: true };
  if (table.skipped > 0) return { text: `${table.skipped} skipped`, urgent: true };
  if (table.already > 0) return { text: `${table.already} already in Relay`, urgent: false };
  return { text: "Nothing to fix", urgent: false };
}

function FileBox({ table, label, open, onOpen }: { table: ImportTable; label: string; open: boolean; onOpen: () => void }) {
  const Icon = table.kind ? ICONS[table.kind] : FileQuestion;
  const resting = restingLine(table);
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls="file-details"
      onClick={onOpen}
      className={cn(
        "flex h-full w-full flex-col rounded-xl border border-border bg-surface p-5 text-left transition-colors duration-200 hover:border-accent/60 focus-visible:border-accent/60",
        open && "border-accent/60",
      )}
    >
      <span className="flex items-center gap-2.5 font-semibold">
        <Icon className="size-[18px] text-muted-foreground" strokeWidth={1.7} aria-hidden />
        {label}
      </span>
      <span className="mt-3 flex items-baseline gap-2">
        <span className="font-serif text-[44px] leading-none">{table.new}</span>
        <span className="text-sm text-muted-foreground">new</span>
      </span>
      <span className={cn("mt-4 text-[13px] leading-snug text-muted-foreground", resting.urgent && "font-semibold text-warn")}>{resting.text}</span>
    </button>
  );
}

function FileDetails({
  table,
  found,
  agreed,
  busy,
  onKind,
  onColumn,
  onAgreed,
}: {
  table: ImportTable;
  found: ImportCheck;
  agreed: boolean;
  busy: boolean;
  onKind: (kind: ImportKind) => void;
  onColumn: (header: string, field: string) => void;
  onAgreed: (agreed: boolean) => void;
}) {
  const fields = found.kinds.find((kind) => kind.name === table.kind)?.fields ?? [];
  const matched = table.columns.filter((column) => column.field).length;
  const issues = found.issues.filter((issue) => issue.source === table.source);
  return (
    <Card id="file-details" className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <h2 className="min-w-0 font-semibold break-words">{table.source}</h2>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Holds</span>
          <select
            value={table.kind ?? ""}
            disabled={busy}
            onChange={(event) => onKind(event.target.value as ImportKind)}
            className={cn(inputStyles, "h-9 px-2")}
          >
            {table.kind === null && <option value="">Choose what this is</option>}
            {found.kinds.map((kind) => (
              <option key={kind.name} value={kind.name}>
                {kind.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {table.kind === "applicants" && (
        <label className="flex items-start gap-3 border-t border-border px-5 py-3.5 text-sm">
          <input
            type="checkbox"
            checked={agreed}
            disabled={busy}
            onChange={(event) => onAgreed(event.target.checked)}
            className="mt-0.5 size-4 accent-accent"
          />
          Every applicant here agreed to us reading their resume.
        </label>
      )}
      {issues.length > 0 && (
        <ul aria-label="Rows to look at" className="max-h-96 divide-y divide-border overflow-y-auto border-t border-border text-sm">
          {issues.map((issue, i) => (
            <li key={i} className="flex items-start gap-3 px-5 py-3.5">
              <span className="min-w-0 flex-1 leading-snug">
                <span className="block font-semibold">{issue.who}</span>
                <span className="block text-muted-foreground">
                  {issue.row !== null && `Row ${issue.row}. `}
                  {issue.message}
                </span>
              </span>
              {issue.level === "skipped" && <Badge tone="warn">Skipped</Badge>}
            </li>
          ))}
        </ul>
      )}
      {table.kind !== null && table.columns.length > 0 && (
        <details key={String(table.missing.length > 0)} open={table.missing.length > 0} className="border-t border-border px-5 py-3.5">
          <summary className="cursor-pointer text-sm text-muted-foreground pointer-coarse:py-2">
            {matched} of {table.columns.length} columns matched
          </summary>
          {table.missing.length > 0 && <p className="mt-3 text-sm text-warn">Choose the column for: {table.missing.join(", ")}.</p>}
          <ul className="mt-3 grid gap-x-8 gap-y-2 md:grid-cols-2">
            {table.columns.map((column, i) => (
              <li key={`${i}-${column.header}`} className="grid grid-cols-2 items-center gap-3 text-sm">
                <span className="truncate" title={column.header}>
                  {column.header}
                </span>
                <select
                  aria-label={`What ${column.header} holds`}
                  value={column.field ?? ""}
                  disabled={busy}
                  onChange={(event) => onColumn(column.header, event.target.value)}
                  className={cn(inputStyles, "h-9 w-full px-2", !column.field && "text-muted-foreground")}
                >
                  <option value="">Leave out</option>
                  {fields.map((field) => (
                    <option key={field.name} value={field.name}>
                      {field.label}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function Done({ totals, notStarted, onAgain }: { totals: ImportTotals; notStarted: string[]; onAgain: () => void }) {
  return (
    <Card className="p-6">
      <p role="status" className="flex items-center gap-2 text-lg font-semibold">
        <Check aria-hidden className="size-5 text-good" />
        Imported
      </p>
      <div className="mt-5">
        <Totals totals={totals} />
      </div>
      {totals.new_hires > 0 && <p className="mt-5 text-sm">Each new hire now waits for the offer approver. Onboarding starts after that.</p>}
      {totals.applicants > 0 && <p className="mt-2 text-sm">Applicants are being read now, and then wait for HR to shortlist them.</p>}
      {notStarted.length > 0 && (
        <p role="alert" className="mt-2 text-sm text-danger">
          Hiring did not start for {notStarted.join(", ")}. They are saved, so please check that the hiring workflow is active.
        </p>
      )}
      <div className="mt-6 flex flex-wrap gap-2">
        <Link href="/employees" className={buttonVariants({ variant: "primary" })}>
          See employees
        </Link>
        {totals.new_hires > 0 && (
          <Link href="/hires" className={buttonVariants()}>
            See new hires
          </Link>
        )}
        {totals.applicants > 0 && (
          <Link href="/hiring" className={buttonVariants()}>
            See applicants
          </Link>
        )}
        <Button variant="ghost" onClick={onAgain}>
          Import more
        </Button>
      </div>
    </Card>
  );
}

interface Work {
  files: File[];
  choices: ImportChoices;
  agreed: boolean;
}

function Import() {
  const client = useQueryClient();
  const [work, setWork] = useState<Work | null>(null);
  const check = useMutation({ mutationFn: (next: Work) => api.checkImport(next.files, next.choices, next.agreed) });
  const run = useMutation({
    mutationFn: ({ files, choices, agreed }: Work) => api.runImport(files, choices, agreed, check.data?.fingerprint ?? ""),
    onSuccess: () => void client.invalidateQueries(),
  });
  const busy = check.isPending || run.isPending;

  const look = (next: Work) => {
    setWork(next);
    run.reset();
    check.mutate(next);
  };
  const again = () => {
    setWork(null);
    check.reset();
    run.reset();
  };
  const change = (source: string, edit: (choice: ImportChoices[string]) => ImportChoices[string]) => {
    if (work) look({ ...work, choices: { ...work.choices, [source]: edit(work.choices[source] ?? {}) } });
  };

  if (run.data) return <Done totals={run.data.totals} notStarted={run.data.not_started} onAgain={again} />;

  // The last result stays on screen while a correction is checked.
  const found = check.data;
  if (!work || (!found && !check.isPending)) {
    return (
      <>
        <FilePicker busy={check.isPending} onFiles={(files) => look({ files, choices: {}, agreed: false })} />
        {check.isError && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {errorMessage(check.error)}
          </p>
        )}
        <p className="mt-4 text-sm text-muted-foreground">
          Want to try it first?{" "}
          <a href="/samples/another-hr-system.zip" download className="font-semibold text-foreground underline underline-offset-4">
            Download a made-up export
          </a>{" "}
          and drop it here.
        </p>
      </>
    );
  }
  return <Result work={work} found={found} busy={busy} importing={run.isPending} error={check.error ?? run.error} onLook={look} onChange={change} onRun={() => run.mutate(work)} onAgain={again} />;
}

function Result({
  work,
  found,
  busy,
  importing,
  error,
  onLook,
  onChange,
  onRun,
  onAgain,
}: {
  work: Work;
  found?: ImportCheck;
  busy: boolean;
  importing: boolean;
  error: Error | null;
  onLook: (next: Work) => void;
  onChange: (source: string, edit: (choice: ImportChoices[string]) => ImportChoices[string]) => void;
  onRun: () => void;
  onAgain: () => void;
}) {
  const [opened, setOpened] = useState<string | null>(null);
  if (!found) return <FilePicker busy onFiles={() => undefined} />;
  // A file that cannot be used yet opens by itself. The rest wait until asked.
  const shown = found.tables.find((table) => table.source === opened) ?? (opened === null ? found.tables.find(isStuck) : undefined);
  const labelOf = (table: ImportTable) => found.kinds.find((kind) => kind.name === table.kind)?.label ?? "Not recognised";
  const signIns = found.totals.sign_ins;
  return (
    <div className="space-y-6" aria-busy={busy}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl">{found.ready ? "Ready to import" : "Nothing new to import"}</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {found.ready
              ? signIns > 0
                ? `${signIns} ${signIns === 1 ? "manager" : "managers"} will be able to sign in.`
                : "Open a box to look inside."
              : "Everyone here is already in Relay, or needs a correction."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" disabled={busy} onClick={onAgain}>
            Choose other files
          </Button>
          {found.ready && (
            <Button variant="primary" disabled={busy || Boolean(error)} onClick={onRun}>
              {importing ? "Importing…" : busy ? "Checking…" : "Import now"}
            </Button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(error)}
        </p>
      )}
      <ul aria-label="Your files" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {found.tables.map((table) => (
          <li key={table.source} className="min-w-0">
            <FileBox
              table={table}
              label={labelOf(table)}
              open={shown === table}
              onOpen={() => setOpened(shown === table ? "" : table.source)}
            />
          </li>
        ))}
      </ul>
      {shown && (
        <FileDetails
          key={shown.source}
          table={shown}
          found={found}
          agreed={work.agreed}
          busy={busy}
          onKind={(kind) => {
            setOpened(shown.source);
            onChange(shown.source, () => ({ kind }));
          }}
          onColumn={(header, field) => {
            setOpened(shown.source);
            onChange(shown.source, (choice) => ({ ...choice, columns: { ...choice.columns, [header]: field } }));
          }}
          onAgreed={(agreed) => onLook({ ...work, agreed })}
        />
      )}
      {found.issues_total > found.issues.length && (
        <p className="text-sm text-muted-foreground">
          Showing the first {found.issues.length} of {found.issues_total} rows to look at.
        </p>
      )}
      {found.left_out.length > 0 && (
        <ul aria-label="Files not used" className="space-y-1 border-t border-border pt-4 text-sm text-muted-foreground">
          {found.left_out.map((file) => (
            <li key={file.name}>
              <span className="font-semibold break-all text-foreground">{file.name}</span> was not used. {file.why}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function ImportPage() {
  const { hasRole } = useAuth();
  return (
    <>
      <PageHeader
        title="Import people"
        description="A one-time move from your old HR system."
      />
      {hasRole("hr_admin") ? <Import /> : <EmptyState title="Only an HR Admin can import people" />}
    </>
  );
}
