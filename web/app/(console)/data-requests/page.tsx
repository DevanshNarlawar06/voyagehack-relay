"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, type Tone } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateTime, humanize } from "@/lib/format";
import type { DataRequestType } from "@/lib/types";

const TYPES: { type: DataRequestType; label: string; detail: string }[] = [
  { type: "access", label: "See my data", detail: "A copy of what Relay holds about you and why." },
  { type: "correction", label: "Correct my data", detail: "HR Ops reviews the change." },
  { type: "erasure", label: "Erase my data", detail: "HR Admin decides, keeping only what the law requires." },
];

const CORRECTABLE = [
  { field: "full_name", label: "Name", type: "text" },
  { field: "phone", label: "Phone", type: "tel" },
  { field: "email", label: "Personal email", type: "email" },
  { field: "dob", label: "Date of birth", type: "date" },
];
const INPUT = "mt-1 h-10 w-full rounded-md border border-border bg-surface px-3 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base";

// These decide what to offer, from rbac.yaml. The API still decides what is allowed.
const CAN_RAISE = ["hr_admin", "hr_ops", "manager", "employee"];
const CAN_OPEN_RUNS = ["hr_admin", "hr_ops", "auditor", "developer"];

const STATUS_TONES: Record<string, Tone> = {
  open: "turn",
  in_progress: "accent",
  completed: "good",
  partly_completed: "warn",
  rejected: "warn",
};

function asText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Nothing";
  if (Array.isArray(value)) return value.length === 0 ? "Nothing" : value.map(asText).join("; ");
  if (typeof value === "object") return Object.entries(value).map(([name, item]) => `${humanize(name)}: ${asText(item)}`).join(", ");
  return typeof value === "boolean" ? (value ? "Yes" : "No") : String(value);
}

/** The person's own copy, or the one HR Admin opens to deliver it. */
function DataCopy({ id, person }: { id: string; person: string }) {
  const copy = useMutation({ mutationFn: () => api.openDataCopy(id), gcTime: 0 });
  if (copy.data) {
    return (
      <dl className="max-w-xl space-y-1.5 text-[13px]">
        {Object.entries(copy.data).map(([name, value]) => (
          <div key={name}>
            <dt className="font-semibold">{humanize(name)}</dt>
            <dd className="text-muted-foreground">{asText(value)}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return (
    <>
      <Button size="sm" disabled={copy.isPending} onClick={() => copy.mutate()} aria-label={`Open the copy for ${person}`}>
        Open the copy
      </Button>
      {copy.isError && (
        <p role="alert" className="mt-1 text-danger">
          {errorMessage(copy.error)}
        </p>
      )}
    </>
  );
}

export default function DataRequestsPage() {
  const client = useQueryClient();
  const { hasRole } = useAuth();
  const canRaise = hasRole(...CAN_RAISE);
  const canOpenRuns = hasRole(...CAN_OPEN_RUNS);
  const canOpenCopies = hasRole("hr_admin", "manager", "employee");
  const [confirmingErasure, setConfirmingErasure] = useState(false);
  const requests = useQuery({
    queryKey: ["data-requests"],
    queryFn: () => api.dataRequests(),
    // Relay or HR may finish one while the page is open.
    refetchInterval: ({ state }) => (state.data?.some((row) => ["open", "in_progress"].includes(row.status)) ? 3_000 : false),
  });
  const [details, setDetails] = useState("");
  const [field, setField] = useState("");
  const [newValue, setNewValue] = useState("");
  const change = field && newValue.trim() ? { field, new_value: newValue.trim() } : undefined;
  const raise = useMutation({
    mutationFn: (type: DataRequestType) => api.raiseDataRequest(type, details.trim(), type === "correction" ? change : undefined),
    onSuccess: () => {
      setField("");
      setNewValue("");
      setDetails("");
      void client.invalidateQueries({ queryKey: ["data-requests"] });
    },
  });

  return (
    <>
      <PageHeader
        title="Data requests"
        description={
          canRaise
            ? "DPDP rights: see, correct or erase your own data. Each request runs as a workflow, and erasure is decided by a named person."
            : "DPDP requests people have raised. Each runs as a workflow, and erasure is decided by a named person."
        }
      />
      {canRaise && (
      <Card className="mb-5 p-5">
        <h2 className="font-semibold">Raise a request about your own data</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="request-field" className="block text-sm">
              Which detail is wrong (for a correction)
            </label>
            <select id="request-field" value={field} onChange={(event) => { setField(event.target.value); setNewValue(""); }} className={INPUT}>
              <option value="">Something else, described below</option>
              {CORRECTABLE.map((item) => (
                <option key={item.field} value={item.field}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          {field && (
            <div>
              <label htmlFor="request-value" className="block text-sm">
                What it should be
              </label>
              <input
                id="request-value"
                type={CORRECTABLE.find((item) => item.field === field)?.type}
                value={newValue}
                maxLength={200}
                autoComplete="off"
                onChange={(event) => setNewValue(event.target.value)}
                className={INPUT}
              />
            </div>
          )}
        </div>
        <label htmlFor="request-details" className="mt-3 block text-sm">
          What should change, or why (needed for a correction)
        </label>
        <textarea
          id="request-details"
          value={details}
          maxLength={1000}
          rows={2}
          onChange={(event) => setDetails(event.target.value)}
          placeholder="For example: my surname is spelt Singh, not Sing"
          className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base"
        />
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {TYPES.map(({ type, label, detail }) => (
            <div key={type} className="rounded-md border border-border p-4">
              <Button
                size="sm"
                variant="secondary"
                disabled={raise.isPending || confirmingErasure || (type === "correction" && (field ? !change : !details.trim()))}
                onClick={() => (type === "erasure" ? setConfirmingErasure(true) : raise.mutate(type))}
              >
                {label}
              </Button>
              <p className="mt-2 text-[13px] text-muted-foreground">{detail}</p>
            </div>
          ))}
        </div>
        {confirmingErasure && (
          <div role="group" aria-label="Confirm erasure request" className="mt-3 rounded-md border border-border p-4">
            <p className="text-sm">
              Send HR Admin a request to erase your data? They decide, and anything the law requires Relay to keep stays.
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setConfirmingErasure(false);
                  raise.mutate("erasure");
                }}
              >
                Send erasure request
              </Button>
              <Button size="sm" onClick={() => setConfirmingErasure(false)}>
                Cancel
              </Button>
            </div>
          </div>
        )}
        {raise.isSuccess && (
          <p role="status" className="mt-3 text-sm">
            Request raised. You will get an email when it is answered.
          </p>
        )}
        {raise.isError && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {errorMessage(raise.error)}
          </p>
        )}
      </Card>
      )}

      {requests.isPending && <LoadingState label="Loading data requests" />}
      {requests.isError && <ErrorState error={requests.error} onRetry={() => requests.refetch()} />}
      {requests.data?.length === 0 && <EmptyState title="No data requests" description="Requests appear here once someone raises one." />}
      {requests.data && requests.data.length > 0 && (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-[13px] text-muted-foreground">
              <tr>
                <th className="px-5 py-3 font-normal">Person</th>
                <th className="px-5 py-3 font-normal">Request</th>
                <th className="px-5 py-3 font-normal">Status</th>
                <th className="px-5 py-3 font-normal">Raised</th>
                {canOpenRuns && <th className="px-5 py-3 font-normal">Run</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {requests.data.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className="px-5 py-3 text-left font-semibold">
                    {row.person_name}
                  </th>
                  <td className="px-5 py-3">{humanize(row.type)}</td>
                  <td className="px-5 py-3">
                    <Badge tone={STATUS_TONES[row.status] ?? "neutral"}>{humanize(row.status)}</Badge>
                    {row.type === "access" && row.status === "completed" && (canOpenCopies || !canOpenRuns) && (
                      <div className="mt-2">
                        <DataCopy id={row.id} person={row.person_name} />
                      </div>
                    )}
                  </td>
                  <td className="px-5 py-3 text-muted-foreground">{dateTime(row.created_at)}</td>
                  {canOpenRuns && (
                    <td className="px-5 py-3">
                      {row.run_id ? (
                        <Link href={`/runs/${row.run_id}`} className="font-semibold text-accent hover:underline">
                          View run
                        </Link>
                      ) : (
                        <span className="text-muted-foreground">Not started</span>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </>
  );
}
