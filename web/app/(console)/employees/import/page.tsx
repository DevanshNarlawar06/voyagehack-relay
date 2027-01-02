"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, FileUp } from "lucide-react";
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
const SHOWN = 8;

const rows = (count: number) => `${count} ${count === 1 ? "row" : "rows"}`;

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
        "flex cursor-pointer flex-col items-center gap-3 rounded-xl border-2 border-dashed border-border bg-surface px-6 py-16 text-center transition-colors focus-within:border-accent hover:border-accent/50",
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

function TableCard({
  table,
  kinds,
  busy,
  onKind,
  onColumn,
}: {
  table: ImportTable;
  kinds: ImportCheck["kinds"];
  busy: boolean;
  onKind: (kind: ImportKind) => void;
  onColumn: (header: string, field: string) => void;
}) {
  const fields = kinds.find((kind) => kind.name === table.kind)?.fields ?? [];
  const unused = table.columns.filter((column) => !column.field).length;
  const stuck = table.kind === null || table.missing.length > 0;
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h3 className="min-w-0 font-semibold break-words">{table.source}</h3>
        {stuck ? (
          <Badge tone="warn">Needs your help</Badge>
        ) : (
          <span className="text-sm text-muted-foreground">
            {[
              `${table.new} new`,
              table.already > 0 && `${table.already} already in Relay`,
              table.skipped > 0 && `${table.skipped} skipped`,
            ]
              .filter(Boolean)
              .join(", ")}
          </span>
        )}
        <label className="ml-auto flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Holds</span>
          <select
            value={table.kind ?? ""}
            disabled={busy}
            onChange={(event) => onKind(event.target.value as ImportKind)}
            className={cn(inputStyles, "h-9 px-2")}
          >
            {table.kind === null && <option value="">Choose what this is</option>}
            {kinds.map((kind) => (
              <option key={kind.name} value={kind.name}>
                {kind.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {table.missing.length > 0 && (
        <p className="mt-3 text-sm text-warn">
          No column found for: {table.missing.join(", ")}. Choose it below, and this file can be imported.
        </p>
      )}
      {table.kind !== null && table.columns.length > 0 && (
        <details className="mt-3" open={table.missing.length > 0}>
          <summary className="cursor-pointer text-sm font-semibold pointer-coarse:py-2">
            {table.columns.length - unused} of {table.columns.length} columns matched
          </summary>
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

function Issues({ check }: { check: ImportCheck }) {
  const [all, setAll] = useState(false);
  if (check.issues.length === 0 && check.left_out.length === 0) return null;
  const shown = all ? check.issues : check.issues.slice(0, SHOWN);
  return (
    <section aria-labelledby="look-at">
      <h2 id="look-at" className="text-2xl">
        Worth a look
      </h2>
      <Card className="mt-3">
        <ul className="divide-y divide-border text-sm">
          {check.left_out.map((file) => (
            <li key={file.name} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-5 py-3">
              <Badge tone="warn">Not used</Badge>
              <span className="font-semibold break-all">{file.name}</span>
              <span className="text-muted-foreground">{file.why}</span>
            </li>
          ))}
          {shown.map((issue, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-5 py-3">
              <Badge tone={issue.level === "skipped" ? "warn" : "neutral"}>{issue.level === "skipped" ? "Skipped" : "Note"}</Badge>
              <span className="font-semibold">{issue.who}</span>
              <span>{issue.message}</span>
              <span className="text-muted-foreground sm:ml-auto">
                {issue.source}
                {issue.row !== null && `, row ${issue.row}`}
              </span>
            </li>
          ))}
        </ul>
        {!all && check.issues.length > SHOWN && (
          <Button variant="ghost" className="m-2" onClick={() => setAll(true)}>
            Show all {check.issues.length}
          </Button>
        )}
      </Card>
      {check.issues_total > check.issues.length && (
        <p className="mt-2 text-sm text-muted-foreground">
          These are the first {check.issues.length} of {check.issues_total}.
        </p>
      )}
    </section>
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
  if (!found) return <FilePicker busy onFiles={() => undefined} />;
  const skipped = found.tables.reduce((sum, table) => sum + table.skipped, 0);
  return (
    <div className="space-y-8" aria-busy={busy}>
      <Card className="p-6">
        {found.ready ? (
          <>
            <h2 className="text-2xl">Ready to import</h2>
            <div className="mt-5">
              <Totals totals={found.totals} />
            </div>
            {skipped > 0 && (
              <p className="mt-5 text-sm text-muted-foreground">
                {rows(skipped)} will be skipped. Fix them in your file and import it again: people already in Relay are not added twice.
              </p>
            )}
          </>
        ) : (
          <>
            <h2 className="text-2xl">Nothing new to import</h2>
            <p className="mt-2 text-sm text-muted-foreground">Everyone in these files is already in Relay, or needs a correction below.</p>
          </>
        )}
        <div className="mt-6 flex flex-wrap items-center gap-2">
          {found.ready && (
            <Button variant="primary" disabled={busy || Boolean(error)} onClick={onRun}>
              {importing ? "Importing…" : busy ? "Checking…" : "Import now"}
            </Button>
          )}
          <Button variant={found.ready ? "ghost" : "primary"} disabled={busy} onClick={onAgain}>
            Choose other files
          </Button>
        </div>
        {error && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {errorMessage(error)}
          </p>
        )}
      </Card>

      <section aria-labelledby="your-files">
        <h2 id="your-files" className="text-2xl">
          Your files
        </h2>
        <div className="mt-3 space-y-3">
          {found.tables.map((table) => (
            <TableCard
              key={table.source}
              table={table}
              kinds={found.kinds}
              busy={busy}
              onKind={(kind) => onChange(table.source, () => ({ kind }))}
              onColumn={(header, field) =>
                onChange(table.source, (choice) => ({ ...choice, columns: { ...choice.columns, [header]: field } }))
              }
            />
          ))}
          {found.tables.some((table) => table.kind === "applicants") && (
            <label className="flex items-start gap-3 text-sm pointer-coarse:py-2">
              <input
                type="checkbox"
                checked={work.agreed}
                disabled={busy}
                onChange={(event) => onLook({ ...work, agreed: event.target.checked })}
                className="mt-0.5 size-4 accent-accent"
              />
              Every applicant in these files agreed to us reading their resume.
            </label>
          )}
        </div>
      </section>

      <Issues check={found} />
    </div>
  );
}

export default function ImportPage() {
  const { hasRole } = useAuth();
  return (
    <>
      <PageHeader
        title="Import people"
        description="Move employees, leave balances, new hires and applicants here from another HR system."
      />
      {hasRole("hr_admin") ? <Import /> : <EmptyState title="Only an HR Admin can import people" />}
    </>
  );
}
