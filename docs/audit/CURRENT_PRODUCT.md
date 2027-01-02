# Current product

What Relay is and does today, checked on 2 January 2027. Gap IDs are in [GAP_REGISTER.md](GAP_REGISTER.md) and evidence IDs in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).

## In one paragraph

Relay runs HR work as governed workflows. A person or event starts a run. Relay does the routine steps, checks a policy before each one, calls outside systems, and stops for a named person on reserved decisions. It records every action and its cost. The engine, policy layer and audit trail are strong. The weak part is the HR outcome: several journeys finish, and pass their own quality check, without achieving what HR asked for.

## Repository state

| Item | Finding |
|---|---|
| Branch audited | `fix/audit-model-id` at `5b82f1e`, clean before the audit. Already merged to `main` by PR 125 |
| `main` | `b7973d4`. The only extra change is README and the collaboration log |
| [PR 127](https://github.com/DevanshNarlawar06/voyagehack-relay/pull/127), open | Import people from ZIP, Excel or CSV. 26 files, about 2,660 lines added |
| [PR 126](https://github.com/DevanshNarlawar06/voyagehack-relay/pull/126), open | Calmer inbox and home. 19 web files, no backend change |
| Size | About 22,400 lines of Python in `relay/`, and 9,900 of TypeScript in `web/` |
| Stack | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 16, CEL, httpx, optional LiteLLM. Next.js 15, React 19, Tailwind 4 |
| Instructions | `CLAUDE.md`, `PRD.md` v1.1 and `docs/collab/PROTOCOL.md`. Extensions must not change `relay/core/` |

### Where it runs

| | Local | Hosted demo | Real production |
|---|---|---|---|
| Processes | API, two workers, mocks, web | API, one worker, mocks and chat apps in one free Render service. Web on Vercel | None exists |
| AI | Offline mock | Gemini, by configuration | Not decided |
| Outside systems | In-memory mocks | In-memory mocks, lost when the service sleeps | None connected |
| Uploaded files | Local disk, encrypted | Disk that the free plan does not keep | Needs durable storage |
| Deployed code | Current | Older than `main`: PR 125 is not deployed | n/a |

## Feature inventory

**Status** describes whether the business result happens. **Integration** is separate, because using mock systems is allowed by the brief.

- Integration levels: **Mock** (simulated), **Ready** (real client exists, not proven here), **None needed**.
- Dependencies are named in the implementation column.

### Hiring

| Feature and purpose | Roles and entry | Implementation | Status | Integration | Limits | Evidence | Improve |
|---|---|---|---|---|---|---|---|
| Jobs with weighted needs | HR: Hiring | `hiring_routes.py`, `Job` | Implemented but partially verified | None needed | No approval for opening a job | Tests | Headcount link later |
| Blind resume reading and scoring, with quoted evidence | HR: applicant page | `resume_reader`, `requirement_matcher`, scoring in code | Implemented but partially verified | None needed | Text only (H4). No bias testing | S2, tests | Evaluate on a labelled set |
| Shortlist, reject and final decision | HR, manager: Inbox | Reserved actions, reason required | Fully implemented and verified | None needed | Direct hires can skip it (N14) | S2 | N14 |
| Interview booking | Automatic | Fixed slot, `calendar` connector | Partially implemented | Mock | Double books (H2) | T7 | H2 |
| Offer approval | Offer approver: Inbox | Reserved `hiring.offer.approve` | Fully implemented and verified | None needed | Pay approval only | S1 | None |
| Offer letter and acceptance | Candidate | None | Missing | n/a | H1 | Code | H1 |

### Onboarding

| Feature and purpose | Roles and entry | Implementation | Status | Integration | Limits | Evidence | Improve |
|---|---|---|---|---|---|---|---|
| Start, terms and employee ID | HR: Hires | `onboarding.v3.yaml`, `relay/rules/hr.py` | Implemented but partially verified | None needed | `/events` can start it twice (N4) | S1, S9 | N4 |
| Upload with consent choices | Joiner: signed link | `web/app/upload`, `uploads.py`, encrypted files | Partially implemented | None needed | No required list (N1), single use (M2) | S3, S6 | N1, M2 |
| Document reading | Automatic | `document_extractor`, text supplied beside the file | Simulated or mocked | None needed | No OCR (O1) | S5 | O1 |
| Identity cross-check | HR: Inbox | `cross_check_identity` | Partially implemented | None needed | M1 to M5, N9 | S4 | M1, M4 |
| Account, laptop, card, payroll and PF together | Automatic | Parallel block, idempotency ledger | Fully implemented and verified on the normal path | Mock | Breaks on rejection or refusal (N2, N3) | S1, S7, S8 | N2, N3 |
| Laptop spend approval | IT spend approver | `approvals.yaml` | Implemented but partially verified | Mock | Reject strands the employee (N2) | S7, S7c | N2 |
| Buddy, manager brief, day one | Automatic | Rules, `comms_drafter` | Implemented but partially verified | Mock | Joiner is never told | S1 | O6 |
| Policy acknowledgement | Joiner | API only | Backend only | None needed | O4, N8 | T3, T4 | O4 |

### Probation, employees and exit

| Feature and purpose | Roles and entry | Implementation | Status | Integration | Limits | Evidence | Improve |
|---|---|---|---|---|---|---|---|
| Probation review | Manager: Inbox | `onboarding_probation.v1.yaml` | **Broken**: looks complete, changes nothing | None needed | N6, P1 | S14, T17 | N6, P1 |
| Employee list and profile | HR: Employees | `views.py`, `Employee`, `LifecycleEvent` | Implemented but partially verified | None needed | Read only. Managers excluded | T9 | N16 |
| Change manager, role, grade, location or pay | None | None | Missing | n/a | N16 | Code | N16 |
| Leave balances | API only | `leave_routes.py`, `rules/leave.py` | Backend only | None needed | No screens | Tests | Screen later |
| Resignation and last day | HR, employee, manager | `exit.v3.yaml`, `rules/exit.py` | Implemented but partially verified | None needed | N5, N10, N13 | S12, T5 | N5 |
| Access removal and asset recovery | Automatic | Lookup, then act | **Broken** when a record is missing | Mock | E1 | S12, S13 | E1 |
| Settlement inputs and sign-off | Finance approver | Gratuity, leave and notice in code | Implemented but partially verified | Mock | Approver can't see the person or amounts (E6) | S12 | E6 |
| Relieving letter and survey | Automatic | Template | Implemented but partially verified | Mock | Sent even when access remains | S13 | E1 |

### Support and privacy

| Feature and purpose | Roles and entry | Implementation | Status | Integration | Limits | Evidence | Improve |
|---|---|---|---|---|---|---|---|
| Ask Relay | Everyone: Ask Relay | `intake`, `helpdesk`, word-match search | Partially implemented | None needed | A1 to A5, N18 | S15, S16 | A1, A3 |
| Confidential complaints | Everyone | Route only, AI skipped | Fully implemented and verified for routing | None needed | No case handling after routing | S16 | Keep route only |
| See my data | Employee: My data | `build_export` | Partially implemented | None needed | Person can't open it (D1) | S17 | D1 |
| Correct or erase my data | Employee, HR | `data_request.v2.yaml` | **Broken**: closes without acting | None needed | D2 | S18, S19 | D2 |
| Withdraw consent | None | None | Missing | n/a | D3 | Code | D3 |
| Retention clean-up | Command line | `rules/retention.py` | Backend only | None needed | Not scheduled (N27) | Tests | N27 |

### Platform and governance

| Feature and purpose | Roles and entry | Implementation | Status | Integration | Limits | Evidence | Improve |
|---|---|---|---|---|---|---|---|
| Workflow engine | All runs | `relay/core/engine/engine.py` | Implemented but partially verified | None needed | N2, N3, N7 | S8, S10, C3 | N2, N7 |
| Policy packs with tests and rollback | HR Admin: Policies | `relay/core/policy` | Fully implemented and verified | None needed | Placeholder values, no regions | S21, C7 | Region support |
| Reserved decisions | Named approvers | Floor in `baseline.py`, additions in YAML | Fully implemented and verified | None needed | Approvers lack context (E4, E6) | S2, S7, C7 | E4 |
| Kill switches | HR Admin: Controls | Checked at each step | Fully implemented and verified | None needed | A call already in flight finishes | S20 | None |
| Audit log | Auditor, HR Admin | Hash chain | Fully implemented and verified | None needed | HR Ops can't see it, by role design | S1, S21 | None |
| Workflow editor | HR Admin | `relay/workflows/editor.py` | Implemented but partially verified | None needed | Small edits only, no preview | T12 | Impact preview |
| Run evaluation | HR: runs | `relay/evaluation/checks.py` | **Partially implemented**: misses false completion | None needed | E2 | S3 to S5, S13 | E2 |
| Insights | HR: Insights | `relay/core/cost/metrics.py` | Partially implemented | None needed | N19, N20 | Code, S13 | N19 |
| Chat apps | Everyone | `relay/slack`, `relay/chat_apps` | Unable to verify live | Ready | Needs real workspaces | Tests | Test before a demo |
| Scaffolds | Developer: command line | `relay/scaffold.py` | Fully implemented and verified | None needed | Generated logic is a stub | T14 | Worked example |
| Simulated connectors | Automatic | 8 YAML files, `mocks/` | Simulated or mocked | Mock | In memory (E3), no auth (N26) | S8, S11 | N26 |

## Looks done, but is not

These are the most serious findings, because the screen says "completed".

| Feature | What it claims | What is true |
|---|---|---|
| Exit | Employee exited | Access may still be live (S13) |
| Document check | Verified | Nothing may have been read (S5) |
| Override | Problem resolved | Details were discarded (S4) |
| Correction and erasure | Completed | Nothing changed (S18, S19) |
| Probation | Confirmed or extended | No state or date changed (T17) |
| Run evaluation | Pass | Six failed outcomes passed |
| Straight-through rate | 100% | Includes the false exit in S13 |

## What is genuinely good

- Reserved decisions can't be completed by an agent, and configuration can't weaken that.
- Policy changes are tested before they go live and can be rolled back.
- Crash recovery and outage handling worked in every test within a run.
- Dates, eligibility, settlement and scoring are code, not AI.
- The product keeps working with AI turned off.
- Workflow changes don't need core changes.
