# Evaluation changes

## What was wrong

The old check asked "did each step finish?". It accepted any step skipped by its own condition. So an exit that found no account, no laptop and no card, and therefore switched nothing off, was given a **pass** and counted as fully automated. Six of the 21 Phase 0 scenarios passed this way.

## What it does now

Each workflow file lists the results it promises (`outcomes:`). After a run ends, the evaluation looks the results up again in the employee record and in the outside systems. It doesn't trust what the run says about itself.

| Result | Meaning |
|---|---|
| Pass | Checked, and it is as promised |
| Fail | Checked, and it isn't |
| Incomplete | The run stopped or something promised was never done |
| Unable to verify | The system didn't answer, or there is nothing to look at. Never counted as a pass |
| Not applicable | This workflow makes no such promise |

There are seven checks. The new one is "Result confirmed" (`business_result`). The others cover steps, policy decisions, rules, outside actions, human decisions and the audit trail.

A run also gets one plain outcome: *verified*, *verified with exceptions*, *not achieved*, *incomplete*, *unable to verify* or *not applicable*. "With exceptions" means a named person let something go and said why.

If a system doesn't answer, Relay asks again for 15 minutes before it says "unable to verify".

## The six false passes

Same scenarios, same inputs as Phase 0.

| Scenario | Phase 0 | Now |
|---|---|---|
| S3 Only a PAN card | Completed, **pass** | Stops before any setup. HR is told what is missing. No evaluation yet, because the run isn't over |
| S4 Name mismatch, override | Completed with no PAN, bank or birth date saved, **pass** | The override saves the details, and marks the documents as accepted by a person, not verified. Pass, and now true |
| S5 Unreadable documents | Completed with nothing read, **pass** | Stops. HR has to enter the details from the documents |
| S13 Exit with records missing | Marked as left, letter sent, **pass** | Three owned tasks. Not marked as left, no relieving letter |
| S18 Approved correction | Record unchanged, **pass** | With a field and a value, the record changes and is checked. With free text, it stays open as a task for HR |
| S19 Approved erasure | Nothing erased, **pass** | Erases what the rules allow now, says what is kept and why, and stays open for what Relay can't reach |

## Tests that prove it can fail

Each breaks one thing behind Relay's back after a good run and expects the evaluation to notice: an account deleted, bank details missing, a document falsely marked verified, an outside action with no record, a leaver whose account is on again, a correction that wasn't written, a probation decision that wasn't written, and a system that is down. They are in `tests/simulation/test_journey_evaluation.py`.

## Metrics

`verified_runs`, `exception_runs`, `unverified_runs` and `verified_rate` sit beside the older completed and straight-through figures. The Insights page shows "Result confirmed" next to "Completed". Quote the first one.

Runs that finished on a workflow version from before this phase are held to what the current version promises. Some old runs that used to show as a pass will now show as not achieved. That is correct.

## Limits

- The outside systems are simulated, so this proves the checking works, not that a real payroll is right.
- It checks that an email was handed to the message service, not that anyone read it.
- AI ran offline (the deterministic stand-in). Nothing here says how good a paid model's answers are.
