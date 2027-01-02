# Verification report

Phase 0 audit, 2 January 2027. This file is the evidence base. Other audit documents cite the IDs here (`S1`, `T1`, `C1`).

## How it was tested

- **Code:** branch `fix/audit-model-id` at `5b82f1e`. It is merged to `main` (`b7973d4`); the two differ only in README and the collaboration log.
- **Isolation:** every scenario ran in its own throwaway Postgres database, with in-process mock systems, a controllable test clock starting 9 November 2026, and the offline mock model. All of those databases were dropped. The demo database, the hosted site and real chat workspaces were not used.
- **Data:** synthetic people only. No paid model call was made.
- **Time:** waits were crossed with the injectable clock that the repo's own tests use. No production control was changed.
- **Method:** the scenarios drive the real API, engine, policy packs and workflow files. Each checks the database, the mock systems, the audit trail, the messages sent and the run evaluation.
- **Harness:** the scenario scripts are temporary and are not in the repo. Phase 1 should turn the failing ones into permanent tests.

**Words used:** *Observed* means a run showed it. *Code review* means it was read in the source and not run. *Unverified* means neither was enough.

## Automated checks

| ID | Check | Result |
|---|---|---|
| C1 | `pytest` unit and policy | 1,274 passed |
| C2 | `pytest` simulation and e2e | 183 passed |
| C3 | Crash test, 20 kill runs | 1 passed. The 100-run version passed in CI on PR 125 |
| C4 | `mypy --strict`, 144 files | Clean |
| C5 | `ruff` check and format, `lint-imports` (3 contracts) | Clean |
| C6 | `relay validate`, 12 workflow files | Valid |
| C7 | Policy pack tests | 68 passed |
| C8 | Web type check and ESLint | Clean |
| C9 | Skill evaluations on the mock model | Ran. Results in [AI_AND_COST_AUDIT.md](AI_AND_COST_AUDIT.md) |
| C10 | Web build and Playwright | **Not run locally**, because a dev console was running from the same folder. CI runs both |

All 1,458 Python tests pass while the failures below exist. The suite mostly tests that steps behave, not that the HR outcome was reached. Some tests lock in current behaviour that this audit calls a defect.

## The 21 required scenarios

"Pass" means the business outcome was reached, not only that the run completed.

| ID | Scenario | Result | What happened |
|---|---|---|---|
| S1 | Happy-path onboarding | **Pass** | 22 of 22 steps, employee active, five external records active, PAN saved, 74 audit events, chain intact. The joiner only ever received the upload link |
| S2 | Rejected candidate | **Pass** | Rejection without a reason was refused (422). With one, the candidate was declined and told |
| S3 | Incomplete documents (PAN only) | **Fail** | No task. Payroll and PF were set up with no bank account, Aadhaar or date of birth. Evaluation: pass |
| S4 | Mismatch | **Fail** | Stops safely. The task names only `pan.name`. Retry repeats the conflict. Override completes, but PAN, Aadhaar, bank and birth date are not saved and the documents are stamped verified. Evaluation: pass |
| S5 | Unreadable documents | **Fail** | Confidence 0.0 goes to HR. Accept stamps all four documents verified with nothing read. Evaluation: pass |
| S6 | Replacement document | **Fail** | The used link is refused (403). With a fresh link from the API, the upload is still refused (409) |
| S7 | Laptop above the limit | **Pass** if approved | Routed to IT spend; the wrong role was refused |
| S7c | Same laptop, rejected | **Fail** | The whole run fails. The employee stays `onboarding` with live account, card, payroll and PF, and no laptop. No task, no message. Restarting is refused (409) |
| S8 | External system down | **Pass** | Parked with a task, then completed on retry. Timeout after commit still gave exactly one of each record |
| S9 | Duplicate event | **Fail** | The console button is protected (409). Posting the same `candidate.offer_accepted` to `/events` started a second run: **two laptops, two accounts, two access cards**. Two resignations gave two parallel exits, and the second overwrote the last working day |
| S10 | Worker interrupted | **Pass** | A second worker took over after the lease expired. One laptop |
| S11 | Application restart | **Partial** | Relay resumes correctly. The mock systems lose every record, and Relay does not notice |
| S12 | Exit, records present | **Pass** | Account disabled, laptop recovered, card revoked, payroll told. The PF registration stays active |
| S13 | Exit, records missing | **Fail** | Four steps skipped, including account, laptop and card. Employee marked exited, relieving letter sent, no task. Evaluation: **pass**; counted as 100% straight-through |
| S14 | Probation after an early exit | **Fail** | The run keeps waiting, then asks the manager to confirm someone who has left. Confirm is accepted |
| S15 | Supported policy question | **Partial** | Gratuity and notice answered with sources. Notice lists every grade, not the asker's. "How many leaves do I get in probation?" gets no number |
| S16 | Unsupported question | **Partial** | Maternity, work from home and a prompt-injection attempt went to HR with nothing invented. HR can only acknowledge, and cannot see who asked |
| S17 | Access request | **Fail** | Closed as completed. The person gets 403 on their own copy. The copy lists which identifiers are held, not their values |
| S18 | Approved correction | **Fail** | Status completed. The record is unchanged. Evaluation: pass |
| S19 | Approved erasure | **Fail** | Status completed. Nothing was erased. Evaluation: pass |
| S20 | Pause and resume | **Pass** | The run paused at the next step, then completed |
| S21 | Policy change | **Pass** | Limit lowered from ₹1,50,000 to ₹50,000. Tests ran before activation, HR Ops was refused, the new limit applied, rollback worked |

**Totals:** 8 pass (S7 on approval only), 3 partial, 10 fail. S7c is counted inside S7. Six of the failures (S3, S4, S5, S13, S18, S19) also received a passing evaluation.

## Extra probes

| ID | Probe | Result |
|---|---|---|
| T1 | Joiner withholds payroll consent, which the page allows | Payroll is denied, the run **fails** with no task, and the employee is stuck |
| T2 | Single-word name ("Madhavan") | Ends in an "outside system not responding" task. The real cause is a name-splitting error, so retry can never work |
| T3 | Policy acknowledgement after the 72-hour link expires | 403. The run waits forever, with no reminder or task |
| T4 | Same, with a fresh link made through the API | Works, run completes. No screen offers it |
| T5 | Resignation ignored for 30 days | No reminder, no due date, no message |
| T6 | Leaver without a manager | Exception task, but no way to name a manager |
| T7 | Two interviews for one manager | Both booked at 11:00 |
| T8 | Hire created without an application or final decision | Accepted (201). Offer approval is still required |
| T9 | Access by role | HR cannot open the audit log. Managers cannot list employees. Finance and IT cannot open runs |
| T10 | Correction and erasure left undecided for 60 days | No due date, no timer, no reminder, no message |
| T11 | Manager looks up their new joiner's onboarding | Run list empty, and the run returns 404 |
| T12 | HR Admin adds an orientation step in the editor | Activated, HR Ops refused, `cross_check` could not be removed, and the run completed with the new step |
| T13 | Grade-based approval by policy text only | Blocked by policy tests, because the workflow does not send `grade` |
| T14 | Scaffold a workflow and a connector | Both generated, validated and passed their tests in a copy of the repo |
| T15 | Worker loses its lease, then reports a failure | It still changed the step that another worker was running |
| T16 | Employee types "I resign" in chat | A resignation starts at once, with no confirmation |
| T17 | Probation outcomes: confirm, extend, refer to HR | All three only close the run. State and probation end date do not change, and nobody is told |

## Not verified, and why

| Item | Reason |
|---|---|
| Slack, Discord and WhatsApp against real services | Needs real workspaces and credentials. Simulation tests pass |
| Gemini quality, cost and latency | Paid or external model calls were ruled out. No result exists in the repo |
| The hosted site | Production was out of scope. Its settings were read from `render.yaml` |
| Real OCR | Not built. `config/app.yaml` uses `sidecar`, meaning text supplied with the file |
| Load and concurrency | No load test exists, and none was run |
| PR 126 and PR 127 | Diffs were read, not run |
| Compatibility with TBO's starter kit | `seed/tbo_starter_kit` is empty |
| Legal correctness | Needs HR or legal. Not an engineering check |

## Side effects

Only files in `docs/audit/` were added. No product code, configuration, branch, pull request or demo data changed during the audit.
