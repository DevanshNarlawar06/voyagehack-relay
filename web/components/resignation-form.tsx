"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { EmployeeSummary } from "@/lib/types";

const FIELD = "mt-1.5 h-10 w-full rounded-md border border-border bg-surface px-3 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base";

function today(): string {
  return new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time
}

/** HR records a resignation it received. The manager must still accept it. */
export function ResignationForm({ employee }: { employee: EmployeeSummary }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const start = useMutation({
    mutationFn: (form: { lastDay: string; reason: string; buyout: boolean }) =>
      api.startExit({
        employee_code: employee.employee_code as string,
        resignation_date: today(),
        requested_last_day: form.lastDay,
        reason: form.reason,
        buyout_requested: form.buyout,
        subject_label: employee.full_name,
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["employee", employee.id] });
      void client.invalidateQueries({ queryKey: ["employees"] });
      void client.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  if (start.data) {
    return (
      <p role="status" className="text-sm">
        Exit started. It is waiting for the manager to accept.{" "}
        {start.data.run_ids[0] && (
          <Link href={`/runs/${start.data.run_ids[0]}`} className="underline">
            Follow the exit
          </Link>
        )}
      </p>
    );
  }
  if (!open) {
    return (
      <Button size="sm" onClick={() => setOpen(true)}>
        Record a resignation
      </Button>
    );
  }
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    start.mutate({
      lastDay: String(data.get("last_day")),
      reason: String(data.get("reason")).trim(),
      buyout: data.get("buyout") === "on",
    });
  };
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-lg border border-border p-3 sm:grid-cols-2">
      <div>
        <label htmlFor="last_day" className="text-sm font-semibold">
          Last day they asked for
        </label>
        <input id="last_day" name="last_day" type="date" required min={today()} className={FIELD} />
      </div>
      <div>
        <label htmlFor="reason" className="text-sm font-semibold">
          Reason they gave
        </label>
        <input id="reason" name="reason" required maxLength={200} autoComplete="off" className={FIELD} />
      </div>
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input type="checkbox" name="buyout" className="size-4 accent-accent" />
        They asked to buy out their notice period
      </label>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" size="sm" variant="primary" disabled={start.isPending}>
          {start.isPending ? "Starting…" : "Start exit"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
      {start.isError && (
        <p role="alert" className="text-sm text-danger sm:col-span-2">
          {errorMessage(start.error)}
        </p>
      )}
    </form>
  );
}
