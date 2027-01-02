# Phase 1 verification report

2 January 2027. Offline AI, synthetic people, simulated outside systems.

## Automated checks

| Check | Result |
|---|---|
| Backend tests, on the final code | **1,540 passed**, 0 failed (1,458 before this phase) |
| Crash test: 100 onboardings, workers killed 59 times | 100 completed, exactly 100 each of laptops, cards and payroll records |
| Type check, lint on `relay` and `tests`, import rules, `relay validate` | Pass |
| Web type check, lint, production build | Pass |
| Browser tests on demo data | 59 of 59 |
| Browser tests against a live backend | 10 of 10. Two of them need a run with conflicting documents, prepared with a temporary script that is not in the repository. Without it they are skipped |
| Migration on a copy of the demo database | Every row kept, audit chain verifies |

One joiner journey and one correction journey timed out once, while several other suites were running on the same computer. Both passed when run again with nothing else running.

**A bug found after the first report:** "New link for the joiner" and a background worker could wait for each other until the database stopped one of them, and HR saw an error. Fixed in `41e1f82`. Its test fails without the fix.

`ruff` reports 2 findings and 3 formatting differences in files this phase didn't touch.

## The 21 Phase 0 scenarios

Re-run with the original scripts and inputs. A changed result was judged by what actually happened, not by whether the run ended.

| Scenario | Phase 0 | Now |
|---|---|---|
| S1 Clean onboarding | Pass | Pass, and verified |
| S2 Rejected candidate | Pass | Pass |
| S3 Only a PAN card | **Fail** | Pass. Stops and asks; nothing is set up |
| S4 Mismatch, override | **Fail** | Pass. Details are saved |
| S5 Unreadable documents | **Fail** | Pass. HR must enter the details |
| S6 Replace a wrong document | **Fail** | Pass, through "Ask for a new document" |
| S7 Laptop above the limit | Pass | Pass |
| S7c Laptop refused | **Fail** | Pass. IT chooses again |
| S8 Outside system down | Pass | Pass. The task now goes to IT, not HR |
| S9 Repeated event | **Fail** | Pass. One run |
| S10 Worker interrupted | Pass | Pass |
| S11 Restart of the simulated systems | Partial | Pass |
| S12 Clean exit | Pass | Pass. Provident fund still isn't closed (N12) |
| S13 Exit with missing records | **Fail** | Pass. Owned tasks, not marked as left |
| S14 Probation after an exit | **Fail** | Pass |
| S15 Policy question | Partial | **Partial.** Leave on probation still gets no number |
| S16 Question for HR | Partial | **Partial.** HR sees who asked but can't reply |
| S17 Copy of my data | **Fail** | Partial. The person opens it; identity numbers are listed, not shown |
| S18 Approved correction | **Fail** | Pass. Applied, or stays open |
| S19 Approved erasure | **Fail** | Pass within Relay. Outside systems stay a task |
| S20 Pause and resume, S21 Policy change | Pass | Pass |

**21 scenarios, before:** 8 pass, 3 partial, 10 fail. **Now:** 18 pass, 3 partial, 0 fail. S7c is a variant of S7 and is not counted in either.

**False evaluation passes:** six before (S3, S4, S5, S13, S18, S19), none now. See [EVALUATION_CHANGES.md](EVALUATION_CHANGES.md).

## The extra cases you asked for

| Case | Result | How it was checked |
|---|---|---|
| Repeated API requests | One run | Test, and the running copy |
| Concurrent duplicates | One run from 8 at once | Test |
| Worker crash after the outside system acted | One record | Test, crash run |
| Restart during onboarding | Carries on | Test |
| Restart before an exit | Records identical before and after | Test, and the running copy |
| Missing account at exit | IT has a task; not marked as left | Test, and the running copy |
| Wrong payroll amount | Stops | Test |
| Rejected laptop | Choose again | Test, browser |
| Refused consent | Asked again, no override | Test, browser |
| Missing identity or bank proof | Stops before setup | Test |
| Old probation after an exit | Closed | Test |
| Approved decision not carried out | Stays open with an owner | Test, browser |
| Incorrect completion | Evaluation fails it | Test |
| Repeated recovery action | Refused | Test |
| Service unavailable | IT task after about 2.5 minutes, then one laptop | Test, and the running copy |
| Someone else's task | Refused | Test |

## Walked on a running copy in real time

Scenario numbers here are the manual guide's. Through the live API: 2 to 7, 10, 11 and 12. In the real screens, by an automated browser: 1, 4, 8 and 9. In scenario 7 only "Extend" was walked; "Confirm" and "Refer to HR" are covered by tests.

## Not run

- **Real documents, real email, real outside systems and paid AI models.** None are available or allowed in this phase.
- **The hosted demo and the demo database.** Neither was touched, apart from the repair described in [MIGRATION_AND_RECOVERY.md](MIGRATION_AND_RECOVERY.md).
- **PR 127** together with this branch.
- **You using it.** An automated browser doesn't tell us whether the screens make sense. That is what the [manual guide](MANUAL_TESTING_GUIDE.md) is for.
