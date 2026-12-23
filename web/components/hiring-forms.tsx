"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import { Button, Card, inputStyles } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/format";
import type { Importance, Job } from "@/lib/types";

const FIELD = cn(inputStyles, "mt-1.5 h-10 w-full px-3");

function Field({ name, label, children }: { name: string; label: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={name} className="text-sm font-semibold">
        {label}
      </label>
      {children}
    </div>
  );
}

const textOf = (data: FormData, key: string) => String(data.get(key) ?? "").trim();

export function NewApplicantForm({ job, onDone }: { job: Job; onDone: () => void }) {
  const client = useQueryClient();
  const [consent, setConsent] = useState(false);
  const add = useMutation({
    mutationFn: (data: FormData) => {
      const file = data.get("resume");
      return api.addApplicant(job.ref, {
        full_name: textOf(data, "full_name"),
        email: textOf(data, "email"),
        consent,
        ...(file instanceof File && file.size > 0 ? { resume: file } : { resume_text: textOf(data, "resume_text") }),
      });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["applicants"] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
      onDone();
    },
  });
  return (
    <Card className="mb-5 p-5">
      <h2 className="font-semibold">Add an applicant for {job.title}</h2>
      <form
        className="mt-4 grid gap-4 sm:grid-cols-2"
        onSubmit={(event: FormEvent<HTMLFormElement>) => {
          event.preventDefault();
          add.mutate(new FormData(event.currentTarget));
        }}
      >
        <Field name="full_name" label="Full name">
          <input id="full_name" name="full_name" required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <Field name="email" label="Email">
          <input id="email" name="email" type="email" required autoComplete="off" className={FIELD} />
        </Field>
        <Field name="resume" label="Resume as a PDF">
          <input id="resume" name="resume" type="file" accept="application/pdf" className={cn(FIELD, "h-auto py-2")} />
        </Field>
        <Field name="resume_text" label="Or paste the text">
          <textarea id="resume_text" name="resume_text" rows={4} className={cn(FIELD, "h-auto py-2")} />
        </Field>
        <label className="flex items-start gap-2.5 text-sm sm:col-span-2">
          <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} className="mt-0.5 size-4 accent-accent" />
          They agreed that we may use this resume to decide on this job.
        </label>
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={!consent || add.isPending}>
            {add.isPending ? "Adding" : "Add applicant"}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </div>
        {add.isError && (
          <p role="alert" className="text-sm text-danger sm:col-span-2">
            {errorMessage(add.error)}
          </p>
        )}
      </form>
    </Card>
  );
}

interface Need {
  key: number;
  text: string;
  importance: Importance;
  must_have: boolean;
}

export function NewJobForm({ onDone }: { onDone: (ref?: string) => void }) {
  const client = useQueryClient();
  const managers = useQuery({ queryKey: ["job-managers"], queryFn: () => api.jobManagers() });
  const [needs, setNeeds] = useState<Need[]>([{ key: 0, text: "", importance: "high", must_have: true }]);
  const change = (key: number, part: Partial<Need>) =>
    setNeeds((rows) => rows.map((row) => (row.key === key ? { ...row, ...part } : row)));
  const create = useMutation({
    mutationFn: (data: FormData) =>
      api.createJob({
        title: textOf(data, "title"),
        department: textOf(data, "department"),
        location: textOf(data, "location"),
        manager_user_id: textOf(data, "manager"),
        requirements: needs.map(({ text, importance, must_have }) => ({ text: text.trim(), importance, must_have })),
      }),
    onSuccess: (job) => {
      void client.invalidateQueries({ queryKey: ["jobs"] });
      onDone(job.ref);
    },
  });
  return (
    <Card className="mb-5 p-5">
      <h2 className="font-semibold">New job</h2>
      <form
        className="mt-4 grid gap-4 sm:grid-cols-2"
        onSubmit={(event: FormEvent<HTMLFormElement>) => {
          event.preventDefault();
          create.mutate(new FormData(event.currentTarget));
        }}
      >
        <Field name="title" label="Job title">
          <input id="title" name="title" required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <Field name="manager" label="Hiring manager">
          <select id="manager" name="manager" required defaultValue="" className={FIELD}>
            <option value="" disabled>
              {managers.isPending ? "Loading managers" : "Choose who makes the final choice"}
            </option>
            {managers.data?.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
          </select>
        </Field>
        <Field name="department" label="Department">
          <input id="department" name="department" required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <Field name="location" label="Location">
          <input id="location" name="location" required minLength={2} maxLength={100} autoComplete="off" className={FIELD} />
        </Field>
        <fieldset className="sm:col-span-2">
          <legend className="text-sm font-semibold">What the job needs</legend>
          <p className="mt-1 text-[13px] text-muted-foreground">
            Things a resume can show, such as “3+ years managing business accounts”. Never anything about the person, such as age.
          </p>
          <ul className="mt-3 space-y-2.5">
            {needs.map((need, index) => (
              <li key={need.key} className="flex flex-wrap items-center gap-2.5">
                <input
                  aria-label={`Need ${index + 1}`}
                  required
                  minLength={3}
                  maxLength={160}
                  value={need.text}
                  onChange={(event) => change(need.key, { text: event.target.value })}
                  className={cn(FIELD, "mt-0 w-auto flex-[1_1_16rem]")}
                />
                <select
                  aria-label={`Importance of need ${index + 1}`}
                  value={need.importance}
                  onChange={(event) => change(need.key, { importance: event.target.value as Importance })}
                  className={cn(FIELD, "mt-0 w-32")}
                >
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={need.must_have}
                    onChange={(event) => change(need.key, { must_have: event.target.checked })}
                    className="size-4 accent-accent"
                  />
                  Must have
                </label>
                {needs.length > 1 && (
                  <Button size="sm" variant="ghost" aria-label={`Remove need ${index + 1}`} onClick={() => setNeeds((rows) => rows.filter((row) => row.key !== need.key))}>
                    <X className="size-4" aria-hidden />
                  </Button>
                )}
              </li>
            ))}
          </ul>
          {needs.length < 12 && (
            <Button
              size="sm"
              className="mt-3"
              onClick={() => setNeeds((rows) => [...rows, { key: Math.max(...rows.map((row) => row.key)) + 1, text: "", importance: "medium", must_have: false }])}
            >
              <Plus className="size-4" aria-hidden /> Add a need
            </Button>
          )}
        </fieldset>
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={create.isPending}>
            {create.isPending ? "Opening" : "Open this job"}
          </Button>
          <Button variant="ghost" onClick={() => onDone()}>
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
