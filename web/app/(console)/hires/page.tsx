"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { Avatar, Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, type Tone } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { inr } from "@/lib/format";
import type { ApplicantPage, Hire, NewHire, OfferStatus } from "@/lib/types";

// These decide what to offer, from rbac.yaml. The API still decides what is allowed.
const CAN_HIRE = ["hr_admin", "hr_ops"];
const GRADES = ["G1", "G2", "G3", "G4", "G5"];
const OFFER: Record<OfferStatus, { label: string; tone: Tone }> = {
  awaiting_approval: { label: "Waiting for approval", tone: "turn" },
  approved: { label: "Offer approved", tone: "good" },
  rejected: { label: "Offer rejected", tone: "bad" },
  not_approved: { label: "No approval recorded", tone: "neutral" },
};
const FIELD = "mt-1.5 h-10 w-full rounded-md border border-border bg-surface px-3 text-sm pointer-coarse:min-h-11 pointer-coarse:text-base";

function Field({ name, label, children }: { name: string; label: string; children: React.ReactNode }) {
  return (
    <div>
      <label htmlFor={name} className="text-sm font-semibold">
        {label}
      </label>
      {children}
    </div>
  );
}

/** `chosen` is the applicant a hiring manager picked; their details fill the form. */
function NewHireForm({ chosen, onDone }: { chosen?: ApplicantPage; onDone: () => void }) {
  const client = useQueryClient();
  const managers = useQuery({ queryKey: ["hire-managers"], queryFn: () => api.hireManagers() });
  const create = useMutation({
    mutationFn: (hire: NewHire) => api.createHire(hire),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["hires"] });
      void client.invalidateQueries({ queryKey: ["applicant"] });
      void client.invalidateQueries({ queryKey: ["applicants"] });
      onDone();
    },
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (key: string) => String(data.get(key) ?? "").trim();
    create.mutate({
      full_name: text("full_name"),
      personal_email: text("personal_email"),
      role_title: text("role_title"),
      grade: text("grade"),
      manager_code: text("manager_code"),
      joining_date: text("joining_date"),
      annual_ctc_inr: Number(text("annual_ctc_inr")),
      ...(chosen && { application_ref: chosen.ref }),
    });
  };
  return (
    <Card className="mb-5 p-5">
      <h2 className="font-semibold">{chosen ? `Offer for ${chosen.name}` : "New hire"}</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        The offer goes to its approver first. Onboarding can start only after they approve it.
      </p>
      <form onSubmit={submit} className="mt-4 grid gap-4 sm:grid-cols-2">
        <Field name="full_name" label="Full name">
          <input id="full_name" name="full_name" defaultValue={chosen?.name} required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <Field name="personal_email" label="Personal email">
          <input id="personal_email" name="personal_email" defaultValue={chosen?.email ?? undefined} type="email" required autoComplete="off" className={FIELD} />
        </Field>
        <Field name="role_title" label="Role">
          <input id="role_title" name="role_title" defaultValue={chosen?.job_title} required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <Field name="manager_code" label="Reports to">
          <select id="manager_code" name="manager_code" required defaultValue="" className={FIELD}>
            <option value="" disabled>
              {managers.isPending ? "Loading managers" : "Choose a manager"}
            </option>
            {managers.data?.map((manager) => (
              <option key={manager.employee_code} value={manager.employee_code}>
                {[manager.full_name, manager.department].filter(Boolean).join(", ")}
              </option>
            ))}
          </select>
        </Field>
        <Field name="grade" label="Grade">
          <select id="grade" name="grade" defaultValue="G2" className={FIELD}>
            {GRADES.map((grade) => (
              <option key={grade}>{grade}</option>
            ))}
          </select>
        </Field>
        <Field name="joining_date" label="Joining date">
          <input
            id="joining_date"
            name="joining_date"
            type="date"
            required
            min={new Date().toISOString().slice(0, 10)}
            className={FIELD}
          />
        </Field>
        <Field name="annual_ctc_inr" label="Annual pay in INR">
          <input id="annual_ctc_inr" name="annual_ctc_inr" type="number" required min={1} step={1} className={FIELD} />
        </Field>
        <div className="flex items-end gap-2">
          <Button type="submit" variant="primary" disabled={create.isPending}>
            {create.isPending ? "Sending…" : "Send for approval"}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </div>
        {(create.isError || managers.isError) && (
          <p role="alert" className="text-sm text-danger sm:col-span-2">
            {errorMessage(create.error ?? managers.error)}
          </p>
        )}
      </form>
    </Card>
  );
}

function HireRow({ hire, canStart }: { hire: Hire; canStart: boolean }) {
  const client = useQueryClient();
  const start = useMutation({
    mutationFn: () => api.startOnboarding(hire.candidate_ref),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["hires"] });
      void client.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  const link = useMutation({ mutationFn: () => api.joinerLink(hire.candidate_ref) });
  const offer = OFFER[hire.offer_status];
  const url = link.data && `${window.location.origin}/upload?token=${encodeURIComponent(link.data.token)}`;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3 text-sm">
      <Avatar name={hire.full_name} />
      <span className="font-semibold">{hire.full_name}</span>
      <Badge tone={hire.stopped ? "bad" : hire.run_id ? "accent" : offer.tone}>
        {hire.stopped ? "Onboarding stopped" : hire.run_id ? "Onboarding started" : offer.label}
      </Badge>
      <span className="text-muted-foreground">
        {[hire.role_title, hire.department, hire.grade, `joins ${hire.joining_date}`].filter(Boolean).join(" · ")}
        {hire.annual_ctc_inr !== null && ` · ${inr(String(hire.annual_ctc_inr), 0)} a year`}
      </span>
      <span className="ml-auto flex items-center gap-3">
        {hire.run_id && !hire.stopped && canStart && (
          <Button size="sm" variant="ghost" disabled={link.isPending} onClick={() => link.mutate()} aria-label={`New link for ${hire.full_name}`}>
            New link for the joiner
          </Button>
        )}
        {hire.run_id && canStart && (
          <Link href={`/runs/${hire.run_id}`} className="hover:underline">
            Follow onboarding
          </Link>
        )}
        {(!hire.run_id || hire.stopped) && canStart && hire.offer_status === "approved" && (
          <Button size="sm" variant="primary" disabled={start.isPending} onClick={() => start.mutate()} aria-label={`Start onboarding for ${hire.full_name}`}>
            {start.isPending ? "Starting…" : hire.stopped ? "Start again" : "Start onboarding"}
          </Button>
        )}
      </span>
      {url && (
        <p role="status" className="w-full rounded-md bg-muted px-4 py-3">
          Send this to {hire.full_name}. It works for 72 hours and shows what they have to do now:{" "}
          <a href={url} target="_blank" rel="noreferrer" className="font-semibold break-all text-accent hover:underline">
            {url}
          </a>
        </p>
      )}
      {link.isError && (
        <p role="alert" className="w-full text-danger">
          {errorMessage(link.error)}
        </p>
      )}
      {start.isError && (
        <p role="alert" className="w-full text-danger">
          {errorMessage(start.error)}
        </p>
      )}
    </li>
  );
}

function HiresContent() {
  const { hasRole } = useAuth();
  const canHire = hasRole(...CAN_HIRE);
  const params = useSearchParams();
  const router = useRouter();
  const application = params.get("application");
  const [adding, setAdding] = useState(params.get("add") === "1");
  const chosen = useQuery({
    queryKey: ["applicant", application],
    queryFn: () => api.applicant(application as string),
    enabled: canHire && Boolean(application),
  });
  const hires = useQuery({ queryKey: ["hires"], queryFn: () => api.hires() });
  return (
    <>
      <PageHeader
        title="New hires"
        description="Add someone who accepted an offer. A named approver decides the offer, then onboarding runs itself."
        actions={
          canHire &&
          !adding && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              Add a new hire
            </Button>
          )
        }
      />
      {canHire && adding && application && chosen.isPending && <LoadingState label="Loading this applicant" />}
      {canHire && adding && chosen.isError && <ErrorState error={chosen.error} onRetry={() => chosen.refetch()} />}
      {canHire && adding && (!application || chosen.data) && (
        <NewHireForm
          chosen={chosen.data}
          onDone={() => {
            setAdding(false);
            if (application) router.replace("/hires");
          }}
        />
      )}
      {hires.isPending && <LoadingState label="Loading new hires" />}
      {hires.isError && <ErrorState error={hires.error} onRetry={() => hires.refetch()} />}
      {hires.data?.length === 0 && <EmptyState title="No new hires yet" description="People you add appear here." />}
      {hires.data && hires.data.length > 0 && (
        <Card>
          <ul className="divide-y divide-border">
            {hires.data.map((hire) => (
              <HireRow key={hire.candidate_ref} hire={hire} canStart={canHire} />
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

export default function HiresPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading new hires" />}>
      <HiresContent />
    </Suspense>
  );
}
