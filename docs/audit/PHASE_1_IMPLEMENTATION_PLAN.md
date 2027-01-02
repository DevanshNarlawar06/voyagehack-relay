# Phase 1 plan: reliability and true outcomes

**Not started.** It begins only when asked.

## Goal

After Phase 1, three statements are true:

1. **Done means done.** No workflow completes while a required outcome is unconfirmed.
2. **Nothing is lost.** Every stopped run has an open task with an owner and a due date.
3. **Once per person.** A repeated event never creates a second run or a second order.

## Scope

15 of the 19 P0 gaps, plus small P1 items that share the same code.

| In | Gaps |
|---|---|
| Work package 1: one run per person | N4, N5, E5, N15 |
| Work package 2: every stop has an owner | N2, N3, M5, N7 |
| Work package 3: outcomes are checked | E1, E2, N1, O2, M4, N17, N19 |
| Work package 4: decisions take effect | N6, P1, D2 (interim step) |
| Work package 5: people can decide | E4, E6, A2, D5, M6, N10 |
| Work package 6: demo stability | E3 |

| Out | Where |
|---|---|
| Joiner page, acknowledgement page, fresh links (O4, N8) | First item of phase 2 |
| Replacement documents (M2) | Phase 2 |
| Carrying out corrections and erasure (D2, full) | Phase 3 |
| New screens, navigation, OCR, SSO | Later phases |

## Work packages

### 1. One run per person (M)

- Put the canonical `employee_id` on every employee run, and use it in `team_subject_ids` and run labels. Backfill existing runs where the match is certain.
- Workflows declare that only one run may be active per subject. `_start_run_in` takes a lock, then returns the existing run or refuses.
- `POST /events` accepts an event key. A repeat returns the first run ID.
- **Likely files:** `relay/core/engine/engine.py`, `relay/core/dsl/model.py`, `relay/db/models.py`, `relay/api/routers.py`, `relay/api/views.py`, one migration.
- **Accepted when:** posting the same accepted offer twice, at once or later, gives one run, one laptop, one account and one card. Two resignations give one exit. A manager can open their joiner's and leaver's runs.

### 2. Every stop has an owner (M)

- A policy denial or a rejected approval opens a task, unless the workflow says failure is final.
- **A denial must never offer "override".** HR can fix the cause and try again, or stop. The policy engine stays in charge.
- A rejected laptop offers a choice of standard laptops, which goes through policy again.
- The failure path checks the lease owner.
- **Likely files:** `engine.py`, a new `onboarding` version, `relay/rules/it.py`.
- **Accepted when:** S7c, T1 and T15 pass. A test across all workflows finds no stopped run without a task. Reserved-decision tests still pass unchanged.

### 3. Outcomes are checked (L)

- Workflows can list required outcomes, such as `account disabled`, each confirmed by a rule or by reading the system back.
- Exit: a missing account, laptop, card or payroll record opens a task for its owner. The owner may record "never issued", with a reason.
- Onboarding: required documents come from configuration, and missing ones go back to the joiner before payroll starts.
- Document state becomes `verified`, `accepted by a person` or `unread`. An override saves accepted values and records who accepted them.
- Payroll compares its amount with the approved offer.
- The evaluation reads the outcome list. Insights shows verified and false completion.
- **Likely files:** `dsl/model.py`, `registry/validate.py`, `engine.py`, `evaluation/checks.py`, `core/cost/metrics.py`, `rules/hr.py`, `exit.v4.yaml`, new `onboarding` version, connector lookups.
- **Accepted when:** S3, S4, S5 and S13 either reach the true outcome or stop with a clear task. None receives a passing evaluation while untrue. A wrong pay amount is denied.

### 4. Decisions take effect (M)

- Probation: confirm updates the state, extend sets a new date and starts a new review, refer opens an HR task. The employee is told.
- Exit closes other open runs for that person and records why.
- Privacy, interim: an approved correction or erasure shows "approved, waiting to be carried out" and opens a task. It is not called completed.
- **Likely files:** `onboarding_probation.v2.yaml`, `data_request.v3.yaml`, `rules/hr.py`, `rules/exit.py`, `rules/dpdp.py`.
- **Accepted when:** S14 passes. Each probation choice changes the record. S18 and S19 no longer claim completion.

### 5. People can decide (M)

- Every task carries a standard subject: name, role and employee code, where the reader's role allows it. Confidential routes stay hidden.
- Finance sees the settlement amounts they sign. The view is logged.
- `sla_defaults` applies to every task without its own times. Due dates appear in the Inbox.
- **Likely files:** `relay/api/task_packet.py`, `relay/api/views.py`, `engine.py`, `web/app/(console)/inbox/page.tsx`.
- **Accepted when:** every open task in all journeys names its person and has a due date. T5 and T10 produce reminders.

### 6. Demo stability (S)

- The mocks save their records to a local file or database, with a reset command.
- **Likely files:** `mocks/store.py`, `mocks/README.md`.
- **Accepted when:** S11 followed by an exit removes all access.

## Order

```mermaid
flowchart LR
  t["Failing tests first"] --> a["1. One run per person"]
  t --> f["6. Demo stability"]
  a --> b["2. Every stop has an owner"]
  b --> c["3. Outcomes are checked"]
  a --> d["4. Decisions take effect"]
  c --> e["5. People can decide"]
  d --> e
  e --> g["All scenarios again"]
```

Use one pull request per package. Write the failing scenario as a test first.

## Database changes

Additive only: `employee_id` and an event key on runs, a partial unique index for active runs, and document state. Outcome results can use the existing evaluation record if it fits. Before adding the index, check for existing duplicates in each database, including the hosted one.

## Rules to keep

- Workflow files are versioned. Running work stays on its version.
- No change to the reserved floor, kill switch or audit chain.
- `relay/core/` changes need agreement with the other session first, through `CONVERSATION.md`, as the protocol says.
- PR 126 changes the Inbox. Merge or settle it before package 5.

## Risks

| Risk | Response |
|---|---|
| A new check blocks the normal path | S1 must still finish with no HR task |
| Too many tasks for HR | Give tasks to the system's owner. Watch the escalation rate |
| Automation figures drop | They should. The old ones counted false completions. Explain it as honesty |
| Existing duplicate runs break the index | Look first, and have a person settle them |
| Two people edit the engine | One pull request at a time on `engine.py` |

## Finished when

1. S3, S4, S5, S7c, S9, S13, S14, T1, T5, T10, T11 and T15 are permanent tests, and pass as defined above. S18 and S19 pass their interim rule.
2. All existing checks still pass, including the crash test. Tests that locked in a defect are changed, with the reason given.
3. The normal onboarding still needs no HR action.
4. The README matches what the tests prove.
