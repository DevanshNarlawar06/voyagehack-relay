import type { ImportCheck } from "@/lib/types";

const field = (name: string, label: string, required = false) => ({ name, label, required });

/** A sample answer: the demo has no server to read the files with. */
export function demoImport(files: File[]): ImportCheck {
  const source = files[0]?.name ?? "employees.csv";
  return {
    fingerprint: "demo",
    ready: true,
    totals: { employees: 46, leave_balances: 46, new_hires: 0, applicants: 0, sign_ins: 5 },
    tables: [
      {
        source,
        kind: "employees",
        columns: [
          { header: "Employee Number", field: "employee_code" },
          { header: "Employee Name", field: "full_name" },
          { header: "Date of Joining", field: "joining_date" },
          { header: "Reporting Manager", field: "manager" },
          { header: "Blood Group", field: null },
        ],
        missing: [],
        rows: 48,
        new: 46,
        already: 1,
        skipped: 1,
      },
    ],
    issues: [
      { source, row: 31, who: "Rhea Thomas", level: "skipped", message: "Joining date is empty." },
      { source, row: 12, who: "Kabir Menon", level: "note", message: "PAN does not look like a PAN, so it is left out." },
    ],
    issues_total: 2,
    left_out: [],
    kinds: [
      {
        name: "employees",
        label: "Employees",
        fields: [
          field("employee_code", "Employee code", true),
          field("full_name", "Full name", true),
          field("joining_date", "Joining date", true),
          field("manager", "Reports to"),
          field("department", "Department"),
        ],
      },
    ],
  };
}
