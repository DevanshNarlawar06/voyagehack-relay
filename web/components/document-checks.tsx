"use client";

// A joiner's documents: one plain status each, and the file one click away.
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";

import { Badge, Button, Card, ErrorState, LoadingState, type Tone } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { humanize } from "@/lib/format";
import type { DocumentCheck, DocumentStatus, RunDetail } from "@/lib/types";

const LABELS: Record<string, string> = {
  pan: "PAN card",
  aadhaar: "Aadhaar card",
  bank_proof: "Bank proof",
  education: "Education certificate",
  photo: "Photo",
  other: "Signed acceptance form",
};

const STATUSES: Record<DocumentStatus, { label: string; tone: Tone }> = {
  verified: { label: "Verified", tone: "good" },
  being_checked: { label: "Being checked", tone: "accent" },
  needs_a_look: { label: "Needs a look", tone: "warn" },
  not_received: { label: "Not received", tone: "neutral" },
};

export const documentLabel = (category: string) => LABELS[category] ?? humanize(category);

function DocumentList({ documents }: { documents: DocumentCheck[] }) {
  const open = useMutation({
    mutationFn: async (id: string) => {
      // The tab opens on the click itself, or the browser blocks it as a pop-up.
      const tab = window.open("", "_blank");
      if (!tab) throw new Error("Your browser blocked the new tab. Allow pop-ups for this site and try again.");
      try {
        const url = URL.createObjectURL(await api.openDocument(id));
        tab.location.href = url;
        window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      } catch (error) {
        tab.close();
        throw error;
      }
    },
  });
  return (
    <>
      <ul aria-label="Documents" className="divide-y divide-border text-sm">
        {documents.map((document, index) => {
          const { label, tone } = STATUSES[document.status];
          const name = documentLabel(document.category);
          const { id } = document;
          return (
            <li key={id ?? `${document.category}-${index}`} className="flex min-h-12 items-center gap-3 py-1.5">
              <span className="min-w-0 flex-1">{name}</span>
              <Badge tone={tone}>{label}</Badge>
              <span className="w-16 text-right">
                {id && document.can_open && (
                  <Button size="sm" variant="ghost" aria-label={`Open ${name}`} disabled={open.isPending} onClick={() => open.mutate(id)}>
                    Open
                  </Button>
                )}
                {id && !document.can_open && <span className="text-[13px] text-muted-foreground">Deleted</span>}
              </span>
            </li>
          );
        })}
      </ul>
      {open.isError && (
        <p role="alert" className="mt-1 text-sm text-danger">
          {errorMessage(open.error)}
        </p>
      )}
      <p className="mt-1 text-[13px] text-muted-foreground">Each time a file is opened, it is recorded.</p>
    </>
  );
}

/** For the employee record. */
export function EmployeeDocuments({ employeeId }: { employeeId: string }) {
  const documents = useQuery({ queryKey: ["employee-documents", employeeId], queryFn: () => api.employeeDocuments(employeeId) });
  if (documents.isPending) return <LoadingState label="Loading documents" rows={2} />;
  if (documents.isError) return <ErrorState error={documents.error} onRetry={() => documents.refetch()} />;
  if (documents.data.length === 0) return <p className="mt-1 text-sm text-muted-foreground">None recorded.</p>;
  return <DocumentList documents={documents.data} />;
}

/** For an onboarding run. Shows nothing to people outside HR, or when there are no documents to speak of. */
export function RunDocuments({ run }: { run: RunDetail }) {
  const { hasRole } = useAuth();
  const documents = useQuery({
    // Asks again only when the run moves, not on every refresh of the page.
    queryKey: ["run-documents", run.id, run.status, run.steps.map((step) => step.status).join()],
    queryFn: () => api.runDocuments(run.id),
    enabled: run.definition_name === "onboarding" && hasRole("hr_admin", "hr_ops"),
    placeholderData: keepPreviousData,
  });
  if (documents.isError) return <ErrorState error={documents.error} onRetry={() => documents.refetch()} />;
  if (!documents.data?.length) return null;
  return (
    <Card className="p-5">
      <h2 className="mb-1 font-semibold">Documents</h2>
      <DocumentList documents={documents.data} />
    </Card>
  );
}
