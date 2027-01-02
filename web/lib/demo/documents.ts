// Joiner documents for the demo data, by employee id or run id.
import type { DocumentCheck, DocumentStatus } from "@/lib/types";

const row = (category: string, status: DocumentStatus): DocumentCheck => ({
  id: status === "not_received" ? null : `doc-${category}`,
  category,
  status,
  can_open: status !== "not_received",
});

const VERIFIED = [row("pan", "verified"), row("aadhaar", "verified"), row("bank_proof", "verified")];
const DOCUMENTS: Record<string, DocumentCheck[]> = {
  "emp-1": VERIFIED,
  "run-0031": VERIFIED,
  "run-0030": VERIFIED,
  "run-0029": [row("pan", "needs_a_look"), row("aadhaar", "being_checked"), row("bank_proof", "not_received")],
};

export const demoDocuments = (id: string): DocumentCheck[] => DOCUMENTS[id] ?? [];

/** A one-pixel picture: enough to show that a file opens. */
export function demoDocument(): Blob {
  const png = atob("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==");
  return new Blob([Uint8Array.from(png, (char) => char.charCodeAt(0))], { type: "image/png" });
}
