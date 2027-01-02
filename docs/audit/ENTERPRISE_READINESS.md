# Enterprise readiness

**Verdict:** Relay is a strong demo platform. It isn't ready for real employees. A supervised pilot would first need the Phase 1 fixes, real sign-in, durable storage, at least one real connector, and a legal review.

None of this is required by the brief, except where [PS_COMPLIANCE_MATRIX.md](PS_COMPLIANCE_MATRIX.md) says so.

## Organisation

| Need | Today | Gap | Priority |
|---|---|---|---|
| Legal entities | One company in `definitions/company/profile.yaml`, used only for display | Policies, payroll and PF depend on it | Before a multi-entity customer |
| Departments and locations | Free text on `Employee` | No list, so spellings drift | Early |
| Reporting line | `Employee.manager_id` | No way to change it (N16) | Early |
| Grades | Code on the employee, tables in rules | Works for one scheme | Later |
| Employment types | None, except a fixed-term gratuity rule | Contractors and interns follow employee rules | Early |
| Regions | Not in rule tables | One leave and notice policy for everyone | Early |
| Holidays | `add_working_days` accepts a list, but none is loaded | Settlement dates can be wrong | Early |
| Time zones | India fixed in workflow files | Overseas offices | Later |
| Approval hierarchy | By role, and by direct manager | No second level or limits by amount band | Later |
| Delegation and absence | None. A task for a named manager can be decided only by them | Approvals stop when someone is away | Before a pilot |
| Effective dates | None | Can't answer "who was the manager in June?" | With N16 |

## Integration

| Need | Today | Gap |
|---|---|---|
| Import | [PR 127](https://github.com/DevanshNarlawar06/voyagehack-relay/pull/127) imports employees, leave, new hires and applicants, with a preview. Unmerged | Policies, org structure, documents, undo |
| Existing HRMS | None | Customers will keep their HRMS at first, so one-way sync is the realistic start |
| API | Versioned REST under `/api/v1` | No API keys or service accounts; list paging |
| Sync | None | Scheduled pull with a change list |
| Reconciliation | None (N24) | Compare directory, assets and payroll with Relay |
| Duplicate people | The import skips people it already knows | No merge |
| Source of truth | Not stated | Decide per field: HRMS, payroll or Relay |
| Connector failures | Strong within one run (S8) | No authentication (N26), circuit breaker or owner per system (N23) |

## Reliability

| Area | Finding |
|---|---|
| Crash recovery | Verified (S10, C3) |
| Repeated calls | Exactly once inside a run. Not across runs (N4) |
| Deadlines | Engine supports them; most tasks don't use them (M6, N10) |
| Recurring jobs | None (N27) |
| Backup and restore | Manual database dump. No restore test was run in this audit |
| Files | Local disk |
| Scale | One API server, because limits are kept in memory. No load test |
| Monitoring | Logs and a health route. No alerts found |

## Security and governance

| Area | Today | Needed for real use |
|---|---|---|
| Sign-in | Demo accounts and a shared code | OIDC single sign-on, session revocation |
| Roles | Enforced on the server, and checked in tests | Limits by department, location or entity |
| Employee access | Can use chat and data requests | Own profile page |
| Sensitive fields | Encrypted columns; hidden in tasks | Reveal on request, with a log (M1, O3) |
| Separation of duties | Approvers have separate roles | `hr_admin` holds every permission. Split policy, access and people rights |
| Secrets | Environment variables. The hosted start script requires a real key, but the app itself falls back to a public development key | Make the app refuse too, outside development |
| Retention | Rules exist | Schedule and evidence (N27) |
| Audit | Hash chain with a check command | Store the latest hash somewhere outside the database |
| Model privacy | Patterns masked before any call | Names, contract and region with the provider (N21) |

**Questions for legal or HR, not engineering:** consent wording, DPDP response times, which records must survive an erasure request, PF and gratuity treatment at exit, notice rules by state, and whether using an overseas model is acceptable.

## Daily use

| Need | Today |
|---|---|
| Bulk actions | None. Each approval is opened one at a time |
| Notifications | Simulated email. Chat alerts only for people who connect one |
| Deadlines | Rarely shown, because due dates aren't set |
| Exceptions | Same three choices for every problem |
| Employee self-service | Chat and data requests. No profile, leave or payslip |
| Manager view | Can't see their team or its runs (T9, T11) |
| Search and paging | Limited (N28) |
| Languages and accessibility | English only. No accessibility audit was done |

## Order for a pilot

1. Correct outcomes: Phase 1.
2. Real sign-in, a required encryption key, durable files and tested restore.
3. One-way employee sync from the current HRMS.
4. One real connector, such as directory, with authentication and reconciliation.
5. Regions, holidays, employment types and delegation.
6. Legal review, then a small supervised group.
