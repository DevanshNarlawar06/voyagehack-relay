# Gap resolution matrix

Gap IDs come from [the gap register](../audit/GAP_REGISTER.md). Scenario IDs come from [the Phase 0 verification report](../audit/VERIFICATION_REPORT.md), which is unchanged.

- **Verified**: built, tested, and seen working on a running copy or in an automated journey.
- **Partial**: the harmful part is fixed and something is left.
- **Open**: not part of this phase. See [REMAINING_GAPS.md](REMAINING_GAPS.md).

## By work package

| Work package | Accepted when | Status |
|---|---|---|
| WP1 One run per business event | The same offer, sent twice or at once, gives one run and one of each record | Verified |
| WP2 Every stop has an owner | Each stopped run has an open task with an owner, a due date and a way on | Verified |
| WP3 Outcomes are confirmed | No run completes with a promised result unconfirmed, unless a named person recorded an exception | Verified |
| WP4 Decisions take effect | Each decision changes the record or stays open with an owner | Verified |
| WP5 People can decide | Each task names its person, the choices, their effect and the due date | Verified |
| WP6 Simulated systems survive a restart | Records are still there after a restart | Verified locally. Partial on the hosted demo, which has no lasting disk |
| WP7 Honest evaluation | The six false passes are gone | Verified |
| WP8 Regression | 21 scenarios and the extra cases re-run | Done. Results in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) |

## By gap

| Gap | What was wrong | Now | Status |
|---|---|---|---|
| N4 | A repeated event ordered everything twice | One run per offer. The repeat returns the first run | Verified |
| N5 | Two exits for one person | One | Verified |
| N1 | Onboarding finished without required documents | Stops before any setup and asks the joiner | Verified |
| N2 | Refusing a laptop broke onboarding | IT chooses another, or records that none is needed | Verified |
| N3 | Refusing a consent broke onboarding | The joiner is asked again. HR can't override it | Verified |
| N6 | Probation decisions changed nothing | Confirm, extend and refer each do what they say | Verified |
| N7 | A late worker could change a step | Lease owner is checked | Verified |
| N8 | Policy acknowledgement could wait forever | Reminder, then a task for HR, and a new link | Verified |
| N9 | One-word names failed as an "outage" | They work | Verified |
| N10 | No reminders on some tasks | Every task has a due date and reminders | Verified |
| N11 | No way to fix a missing manager | Choose another on the task | Verified |
| N15, E5 | Managers couldn't open their team's runs | They can, because runs are linked to the employee | Verified |
| N17 | The pay check was always true | Compares payroll with the approved offer | Verified |
| N19 | False completions counted as successes | Verified runs are counted apart | Verified |
| N23 | Outage tasks always went to HR | The team that owns the system gets them | Verified |
| N29 | README claimed too much | Wording corrected | Verified |
| E1 | An exit could finish without removing access | Missing records become owned tasks | Verified |
| E2 | The evaluation passed E1 | It checks results in the outside systems | Verified |
| E3 | Simulated systems forgot on restart | Kept in a file locally and in Docker. Not on the hosted demo | Partial |
| E4, E6 | Tasks didn't name the person or amounts | They do | Verified |
| O2 | Unread documents were marked verified | Marked as accepted by a person | Verified |
| O4 | No page to acknowledge policies | A step on the joiner's link | Verified |
| O5 | HR couldn't see or resend the link | "New link for the joiner" | Verified |
| M1 | HR saw only the field name of a conflict | Both values on request, recorded | Verified |
| M2 | Couldn't ask for a new document | Can, and it is checked from the start | Verified |
| M3 | Retry repeated the same check | Hidden when nothing could change | Verified |
| M4 | Override didn't save the details | Saves them, with who accepted them | Verified |
| M5 | "Fail" was a dead end | A follow-up task lists what was already set up | Verified |
| M6, M7 | No due date; reason wrongly shown as optional | Both fixed | Verified |
| P1 | Probation stayed open after an exit | Closes | Verified |
| D1 | No screen showed the copy of your data | "Open the copy" for the person. It lists which identity numbers are held, not their values | Partial |
| D2 | Approved privacy changes weren't made | Corrections are applied. Erasure follows the retention rules. The rest stays open as a task | Verified for Relay's own records |
| D4 | Refusing an erasure needed no reason | Needs one | Verified |
| D5, A2, X1, X3 | Ids instead of names, hidden asker, no result after deciding, developer titles | Fixed | Verified |
| Rehire (found in this phase) | Hiring someone again overwrote their first employment | A separate employment | Verified |

Open: H1–H4, O1, O3, O6, P2, E7, D3, D6, A1, A3–A5, X2, X4, N12–N14, N16, N18, N20–N22, N24–N28.
