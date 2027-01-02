# Gap register

The 41 earlier gaps, each checked again, then the new ones. Evidence IDs are in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).

**Priority:** P0 breaks a core outcome or the brief's rules. P1 blocks a journey or misleads people. P2 is real friction. P3 can wait.
**Size:** S is one module. M is several. L crosses backend, workflow and web. XL is a new subsystem. Sizes assume the current code and one developer who knows it.

## Result for the 41

**All 41 are still present on `main`.** None regressed. Open [PR 126](https://github.com/DevanshNarlawar06/voyagehack-relay/pull/126) would partly address X2, X3 and D5, but it is unmerged and was not run. One problem outside the 41, the Audit page not showing the model and masked text, was fixed by [PR 125](https://github.com/DevanshNarlawar06/voyagehack-relay/pull/125). That fix is merged but not deployed to the hosted backend.

## Five root causes

Most gaps come from these. Fix the cause, not each symptom.

| Root cause | What it means | Gaps |
|---|---|---|
| **R1. A finished step is treated as a finished outcome** | Nothing checks that access was removed, a record changed or a detail was saved | E1, E2, O2, M4, D2, N1, N6, N12, N19 |
| **R2. Failed or refused work has no owner** | Denied and rejected steps end the run without a task | M5, N2, N3, N11 |
| **R3. Work is not tied to one employee** | Runs are keyed by employee code, candidate reference or person ID. Nothing stops a second run or closes old ones | E4, E5, E6, D5, P1, A2, N4, N5, N15 |
| **R4. Deadlines exist but are mostly unused** | `sla_defaults` in `config/app.yaml:3` is never read, and `sla_due_at` is never set | M6, T5, T10, N8, N10 |
| **R5. The joiner and employee side was never built** | Work happens by API or script | O3 to O6, M2, D1, D3, A1, H1, H3 |

## The 41 earlier gaps

Status is **Still present** for every row. "Code" in the evidence column means code review only.

### Hiring

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| H1 | No offer letter and no way to accept | S2, code | Hiring ends at pay approval. `hiring.v1.yaml`, `hiring_routes.py` | HR starts onboarding as if the person had accepted | Offer message with accept or decline on a signed page | Onboarding cannot start without a recorded acceptance | P1 / L |
| H2 | Interview times ignore calendars | T7 | A fixed slot is chosen with no availability lookup | Double bookings | Check booked slots first, then a calendar connector | Two interviews for one manager never overlap | P2 / M |
| H3 | Applicants can't apply | Code | No public route | HR types in every applicant | Public job page after the core fixes | An applicant applies, with consent recorded | P3 / L |
| H4 | Scanned resumes can't be read | Code | `pypdf` reads text only | HR pastes text | Reuse the OCR from O1 | A scanned resume is read or sent to HR | P2 / S after O1 |

### Onboarding

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| O1 | Documents aren't read | S5, code | OCR engine is `sidecar`. `document_extractor.py` | Every real upload stops for HR | Local open-source OCR behind the existing setting | A synthetic scan is read, with accuracy reported | P1 / L |
| O2 | Accepting unread documents marks them verified | S5 | `record_verification` (`relay/rules/hr.py:240`) never asks what was read | False identity record; retention counts from a false date | Separate `verified`, `accepted by a person` and `unread` | An unread document is never called verified | P0 / S |
| O3 | HR can't see documents | Code | No view route or screen | HR approves blind | Audited document view, limited by role | HR opens the file from the task and the view is logged | P1 / M |
| O4 | No page to acknowledge policies | T3, T4 | `onboarding.v3.yaml:196` waits for an action that only the API can send | Onboarding can't finish on screen | Acknowledgement page on the joiner link | S1 passes using screens only | P0 / M |
| O5 | HR can't see or copy the upload link | T4 | `POST /documents/links` has no screen | A lost message blocks the joiner | "Send a new link" on the hire | HR sends one without the API | P1 / S |
| O6 | No page for the joiner | S1 | The upload page is single-use | Joiner sees no progress, laptop, buddy or day one | One joiner page over existing run data | Joiner sees status and next action | P1 / M |

### Document mismatch

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| M1 | Only the field name is shown | S4 | `cross_check_identity` (`hr.py:187`) returns names only, to protect data | HR can't judge | Reveal both values on request, by role, with an audit entry | HR compares both values; the view is logged | P1 / M |
| M2 | Can't ask for a new document | S6 | Link is single-use and the wait step has passed | Joiner can't correct a mistake | "Ask for a new document" reopens the wait | A corrected PAN clears the conflict | P0 / L |
| M3 | Retry repeats the same check | S4 | Inputs don't change | HR loops | Offer retry only when something changed | Retry is hidden for an unchanged conflict | P1 / S |
| M4 | Override doesn't save the details | S4 | The conflict is raised before the save, and override skips the rule | Employee has no PAN or bank details | Save what HR accepts, with who accepted it | After an override the record is complete, or lists what is missing | P0 / M |
| M5 | Fail is a dead end | S4 | The run ends with no follow-up | Joiner hears nothing | Close with a reason, and tell HR and the joiner | Every failed run has an owner | P1 / S with N2 |
| M6 | No due date | S4 | R4 | Sits unnoticed | Default due dates for every task | Every open task has a due date and reminders | P1 / S |
| M7 | "Fail" shows its reason as optional | Code, S4 | The inbox pattern misses `fail`; the API refuses it | Confusing error | The API says which options need a reason | Screen and API agree | P2 / S |

### Probation

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| P1 | Probation stays open after an exit | S14 | R3 | Manager is asked to confirm a leaver | Exit closes other open runs for that employee | S14 passes | P0 / M |
| P2 | Can't be finished in a live demo | Code | The wait is real | Can't be shown | Use seeded data with a past date. Do not weaken the timer | A seeded probation decision can be shown live | P3 / S |

### Exit

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| E1 | Exit can finish without removing access | S13 | `exit.v3.yaml:98,111,123,139` skips when a lookup is empty | **A leaver may keep access** | Open a task when a record is missing. Confirm removal before closing | No exit closes with access unconfirmed | P0 / M |
| E2 | The evaluation passes E1 | S13 | `_outcome` accepts any conditional skip (`relay/evaluation/checks.py:116`) | The quality check hides it | Declare required outcomes per workflow and check those | S13 is flagged | P0 / M |
| E3 | Mock systems forget on restart | S11 | `mocks/store.py` is in memory | Demo exits hit E1 | Keep mock data in a file or database | Records survive a restart | P1 / S |
| E4 | Manager's task doesn't name the leaver | S12 | The task packet has no subject | Accepts without knowing who | Standard subject on every task | Every task names its person | P0 / S |
| E5 | Manager's "View run" fails | S12, T11 | `team_subject_ids` (`relay/api/views.py:95`) returns record IDs; runs hold codes | Managers see none of their team's work | Store the employee ID on the run | Managers open exit and onboarding runs for their team | P1 / M |
| E6 | Finance task doesn't name the employee or amounts | S12 | As E4; amounts are sealed | Signs off blind | Name, dates and amounts for the finance approver | Finance sees what they sign | P0 / M |
| E7 | A last day of today waits until 6 pm | Code | Real wait | Can't be shown in the morning | Seeded data, as P2 | An exit can be shown at any hour | P3 / S |

### Personal data requests

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| D1 | No screen shows the copy | S17 | The export is limited to HR Admin and has no page | The person never gets their data | Page for the requester, with values | They open it themselves and the view is logged | P1 / M |
| D2 | Approved changes aren't carried out | S18, S19 | `close_request` (`relay/rules/dpdp.py:177`) only sets a status | "Completed" is untrue | Apply corrections. Erase what the retention rules allow and list what is kept | The record matches the decision before the request closes | P0 / L |
| D3 | Consent can't be withdrawn | Code | No route | The invitation says it can | Withdrawal that stops related work | Withdrawn purposes are denied on the next step | P1 / M |
| D4 | Refusing an erasure needs no reason | S19 | The API pattern (`relay/api/task_decisions.py:22`) and the engine's own list both miss `refuse` | No explanation on record | Let each workflow say which options need a reason | Refusal without a reason is rejected | P2 / S |
| D5 | List shows "person 97f34f52" | S19 | R3 | HR opens each one | Subject name on the run | Names appear where the role allows | P2 / S |
| D6 | Role accounts see a form that fails | S19 | Account has no person | Confusing 409 | Hide the form for them | No dead form | P3 / S |

### Ask Relay

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| A1 | HR can't reply | S16 | The only option is `acknowledged` | A promised answer never comes | Reply that lands in the same conversation | The asker sees HR's answer | P1 / M |
| A2 | HR can't see who asked | S16 | As E4 | HR can't follow up | Show the asker, except on confidential routes | HR sees the name | P1 / S |
| A3 | Few topics | S16 | About 11 passages from one rules file | Common questions go to HR | Approved policy documents as a source | Listed topics answer with a source | P2 / M |
| A4 | Probation leave question gets no number | S15 | Passage has the rule, not the amount | A suggested question fails | Answer from the leave calculation | The number matches `relay/rules/leave.py` | P2 / S |
| A5 | Suggestions disappear | Code | Shown only in an empty chat | People don't know what to ask | Keep a small "what can I ask" control | Always reachable | P3 / S |

### Across journeys

| ID | Gap | Evidence | Root cause and components | Impact | Fix | Done when | P / size |
|---|---|---|---|---|---|---|---|
| X1 | "Decision recorded" and nothing more | Code | No result view | HR doesn't know what happened | Show the next step and its state | The decision page shows what Relay is doing | P1 / M |
| X2 | New tasks are easy to miss | Code | No unread state or email | Late decisions | Unread mark and notification. PR 126 helps | New tasks are marked, and a message is sent | P1 / M |
| X3 | Titles written for developers | Code | Titles come from action names | HR can't tell what is asked | Plain titles in the workflow file | No title shows an action name | P2 / S |
| X4 | No real email, and no screen shows messages | S1 | `notify` is a mock | "You will get an email" isn't true | Message history screen now; real email later | HR sees what was sent and when | P1 / M |

## New gaps

Found in this audit and not in the earlier 41.

| ID | Gap | Evidence | Root cause and components | Impact | Fix and "done when" | P / size |
|---|---|---|---|---|---|---|
| N1 | **Onboarding completes without required documents** | S3 | No required list. `web/app/upload/page.tsx` accepts one file; no step checks the record before payroll | Payroll and PF run with no bank or identity details | Required documents per workflow as configuration, checked before provisioning. S3 stops and asks the joiner | P0 / M |
| N2 | **Rejecting a laptop breaks onboarding** | S7c | A rejected approval fails the run. `engine.py` `decide_task`, `_advance` | Employee stuck with live access and no laptop; can't restart | Rejection opens a task with real choices, such as a cheaper laptop | P0 / M |
| N3 | **Refusing one consent breaks onboarding** | T1 | `PolicyDenied` fails the step with no task (`engine.py:756`) | Same dead end | Explain the effect on the upload page, and send a denial to HR. The task must not let HR bypass the policy | P0 / M |
| N4 | **A repeated event creates duplicate orders** | S9 | Ledger key is run + step + operation, and `POST /events` (`routers.py:92`) has no event key | Two laptops, the brief's own example | One active run per employee and workflow, plus an event key. Replay returns the first run | P0 / M |
| N5 | **Two exits can run for one person** | S9 | As N4 | Last working day overwritten | As N4 | P0 / S with N4 |
| N6 | **Probation decisions change nothing** | T17 | The workflow ends at the human step | Confirm, extend and refer have no effect | Add steps that update state or date, tell the employee, and open a new review or HR task | P0 / M |
| N7 | Worker with a lost lease can alter a step | T15 | `_reload_and_fail` checks status, not the lease owner | Rare wrong state or extra retry | Check the lease owner. T15 passes | P1 / S |
| N8 | Policy acknowledgement can wait forever | T3 | No reminder on the step, and the link expires | Joiner never becomes active | Reminder, escalation and a fresh link | P0 / S with O4 |
| N9 | Single-word names fail | T2 | Code assumes a surname; errors become "outage" | Common Indian names break | Support one-word and non-Latin names. Show unknown errors as errors, not outages | P1 / M |
| N10 | No reminders for resignations or data requests | T5, T10 | R4 | Legal and people deadlines missed silently | Default due dates from configuration | P1 / S with M6 |
| N11 | No way to fix a missing manager | T6 | No employee edit, and no reassign option | Exit can't proceed properly | Reassign on the task | P1 / M |
| N12 | PF registration stays open after exit | S12 | The exit has no PF step | Statutory record left open | Add a step, or a task for finance. Correct treatment needs HR or legal | P2 / S |
| N13 | "I resign" in chat acts at once | T16 | No confirmation turn | A careless line starts an exit | Ask to confirm with the dates | P1 / S |
| N14 | A hire can skip the recorded final decision | T8 | `POST /hires` does not require one | Weakens a reserved decision, though offer approval holds | Require a decision, or a recorded reason for a direct hire | P1 / S |
| N15 | Managers can't see their joiner's onboarding | T11 | As E5 | Managers are blind | As E5 | P1 / with E5 |
| N16 | No way to change an employee's record | Code | No route for manager, department, role, grade, location or pay | The record can't be kept current | Governed change workflow. Role, grade and pay stay human decisions | P1 / L |
| N17 | Pay check is always true | Code | `"ctc_matches_offer": True` (`relay/rules/hr.py:118`) | The "payroll uses approved pay" rule never tests anything | Compare the payroll amount with the approved offer. A mismatch is denied | P0 / S |
| N18 | Ask Relay reads the shipped rules file, not the active policy | Code | `default_retriever` (`relay/skills/retrieval.py:277`) | After a policy change, answers can be out of date | Build passages from the active version | P1 / M |
| N19 | Metrics count false completions as successes | S13 | No verified-outcome measure in `relay/core/cost/metrics.py` | Automation figures overstate | Report verified and false completion | P0 / M with E2 |
| N20 | Cost leaves out hosting, and the monthly projection is empty | Code | `config/volumes.yaml` is null | The brief asks for both | Labelled sample volumes until TBO's arrive | P1 / S |
| N21 | Hosted demo uses Gemini, but it was never evaluated, and names in free text aren't masked | Code | `render.yaml`, `pii_gateway.py` | Unproven quality; possible name exposure | Evaluate on synthetic data, mask names, or use the offline model | P1 / M |
| N22 | Intake evaluation report is out of date | C9 | Labelled set grew from 150 to 164 | Published figures don't match | Regenerate in CI | P2 / S |
| N23 | Outage tasks always go to HR | S8 | Role is fixed in `_on_error` | IT never sees IT problems | Owner per connector | P2 / S |
| N24 | No check that outside systems still match | S11 | No reconciliation job | Drift goes unseen | Scheduled comparison that opens a task | P2 / M |
| N25 | Sign-in is for demos only | Code | Shared code, chosen account, HS256 token, no SSO | Not usable by a company | OIDC sign-in | P2 / L |
| N26 | Connector files can't describe authentication | Code | No such field in `definitions/connectors` | No real system can be connected by configuration | Auth by secret reference | P1 / M |
| N27 | Clean-up workflows are never started on a schedule | Code | A person must run a command; there is no scheduler | Retention limits aren't applied | Scheduled start, with a record of each run | P1 / S |
| N28 | Lists stop at a fixed size, with no paging | Code | `_MAX_RUNS` in `views.py` | Older work disappears | Paging and search | P2 / M |
| N29 | README claims more than the product does | S9, S13 | Written from design | A judge can disprove "never order two laptops" | Correct the claims, or fix N4 and E1 first | P1 / S |

## Totals

| Priority | Earlier 41 | New | All |
|---|---|---|---|
| P0 | 10 | 9 | 19 |
| P1 | 18 | 14 | 32 |
| P2 | 8 | 6 | 14 |
| P3 | 5 | 0 | 5 |
| Total | 41 | 29 | 70 |
