# Development roadmap

## Recommended order

The tentative order is sensible, with four changes.

| Change | Why |
|---|---|
| Hiring and onboarding move **before** company intelligence | Onboarding can't be finished on screen. PR 127 already covers most of the import |
| Measurement moves from phase 10 to **phase 4** | Cost is 15% of the score and has no real figure. Later phases need true numbers to show progress |
| Extension practice moves **up to phase 5** | The live test supports a 20% criterion |
| UX work is spread through each phase | Fixing task names and results belongs with the fix itself. The later phase covers navigation only |

| Phase | Was | Before the finale? |
|---|---|---|
| 0. Audit | 0 | Done |
| 1. Reliability and true outcomes | 1 | **Yes** |
| 2. Hiring and onboarding, on screen | 3 | **Yes** |
| 3. Exit, probation, support, privacy, record changes | 4 | **Yes, the first parts** |
| 4. Measurement and evaluation | 10 | **Yes** |
| 5. Extension kit and connectors | 6 | **Yes, practice and N26** |
| 6. Company setup and import | 2 | Only merging PR 127 |
| 7. Change preview | 5 | If time allows |
| 8. Navigation by role | 7 | Only merging PR 126 |
| 9. Proactive operations | 8 | One or two signals at most |
| 10. Enterprise readiness | 9 | No |
| 11. Final testing and rehearsal | 11 | **Yes, always** |

The finale date isn't recorded in the repo. If time is short, do phases 1, 2, 4, the practice from 5, then 11.

## Scales

- **Priority:** P0 to P3, as in [GAP_REGISTER.md](GAP_REGISTER.md).
- **Size:** S is one module. M is several. L crosses backend, workflow and web. XL is a new subsystem.
- Sizes are relative and assume the current code. They are not dates.

## Phases

### 1. Reliability and true outcomes: P0, size L

- **Objective:** Relay never says "done" when it isn't, never orders twice and never leaves someone stuck.
- **PS:** objectives 1, 5, 6, 8; 20% governance, 15% engineering.
- **Reuse:** engine, ledger, task model, evaluation, editor.
- **Backend:** outcome checks, owner for every failure, one active run per employee and workflow. **Frontend:** person and facts on tasks. **Database:** small additions. **Integration:** mocks that keep their data.
- **Tests:** the failing scenarios become permanent tests.
- **Risks:** touches `relay/core/`, which both sessions share. New workflow versions must not disturb running work.
- **Depends on:** nothing. **Accepted when:** see [PHASE_1_IMPLEMENTATION_PLAN.md](PHASE_1_IMPLEMENTATION_PLAN.md).

### 2. Hiring and onboarding, on screen: P0 and P1, size XL

- **Objective:** a candidate becomes an active employee with no script or API call.
- **PS:** objectives 1, 6, 7; experience 10%.
- **Gaps:** O1, O3 to O6, M1 to M3, N8, N9, H1, H2, X1.
- **Backend:** document replacement, audited viewing, offer acceptance, free-slot check. **Frontend:** joiner page, document compare. **Database:** offer response, document states. **Integration:** local OCR.
- **Tests:** browser test for the full journey, and a mismatch corrected by the joiner.
- **Risks:** OCR quality and memory on the free host. Keep it optional. **Depends on:** phase 1.
- **Accepted when:** S1, S4, S5 and S6 pass using screens only.

### 3. Remaining journeys: P0 and P1, size XL

- **Objective:** decisions have effects, in exit, probation, support, privacy and record changes.
- **PS:** objectives 5, 7; DPDP guardrail.
- **Order:** D2 and D1, A1 and A2, N16, D3, N12, N13, then leave screens.
- **Backend:** change workflow, corrections and erasure, HR replies. **Frontend:** my data, replies, change form. **Database:** dated changes. **Integration:** update directory and payroll mocks.
- **Tests:** S15 to S19 pass. Old values are kept.
- **Risks:** erasure is permanent, and retention rules need a legal check. **Depends on:** phase 1.
- **Accepted when:** no request closes until its change is confirmed.

### 4. Measurement and evaluation: P1, size M

- **Objective:** every figure shown to the jury is true and labelled.
- **PS:** objective 8, the cost rule.
- **Gaps:** N18 to N22, N29, A3.
- **Backend:** verified and false completion, hosting share, projection, spending limit. **Frontend:** Insights labels. **Database:** none expected. **Integration:** one model, only if spending is approved.
- **Tests:** evaluation runs in CI, and figures can be reproduced by one command.
- **Risks:** TBO's volumes may not arrive. Use labelled samples. **Depends on:** phase 1.
- **Accepted when:** cost per verified workflow includes hosting, and the README matches the report.

### 5. Extension kit and connectors: P1, size M

- **Objective:** pass a live extension within the time limit.
- **PS:** objective 2, 20% extensibility.
- **Backend:** connector authentication by secret reference, required-document list, examples. **Frontend:** none needed. **Database:** none expected. **Integration:** one worked example.
- **Tests:** three timed rehearsals by someone who didn't build it.
- **Risks:** practising only easy cases. **Depends on:** phases 1 and 3 (N16).
- **Accepted when:** the eight examples in [PS_COMPLIANCE_MATRIX.md](PS_COMPLIANCE_MATRIX.md) have been tried, with no `relay/core/` change.

### 6. Company setup and import: P2, size L

- **Objective:** move a company in, and show what is missing.
- **Reuse:** PR 127. **Backend:** structure, provenance, undo, readiness report. **Frontend:** setup pages. **Database:** departments, locations, holidays, import records. **Integration:** file import only.
- **Tests:** repeat import, undo, bad files. **Risks:** scope growth. **Depends on:** N16.
- **PS:** objective 5. **Accepted when:** an import can be undone and every value has a source.

### 7. Change preview: P2, size L

- **Objective:** HR sees the effect of a change before it goes live.
- **Reuse:** editor, policy tests, simulation harness. **Backend:** isolated preview runs, replay of past decisions. **Frontend:** comparison view. **Database:** preview results, kept apart. **Integration:** mocks only.
- **Tests:** a preview never touches real records. **Risks:** estimates taken as facts. **Depends on:** phases 1 and 4.
- **PS:** objectives 2, 4. **Accepted when:** exact results and estimates are shown separately.

### 8. Navigation by role: P2, size L

- **Objective:** each role opens to its own work.
- **Reuse:** PR 126. **Backend:** team scope, paging. **Frontend:** menus and first screens. **Database and integration:** none expected.
- **Tests:** each role's first task in a browser test, accessibility check. **Risks:** rebuilding screens that work. **Depends on:** phases 2 and 3.
- **PS:** objective 7, experience. **Accepted when:** HR completes its daily work without an engine word on screen.

### 9. Proactive operations: P2, size M

- **Objective:** Relay raises problems before people ask.
- **Backend:** scheduler, signals from [FUTURE_PRODUCT_DESIGN.md](FUTURE_PRODUCT_DESIGN.md). **Frontend:** signals on Home. **Database:** signal state. **Integration:** reading back from systems.
- **Tests:** clock tests, no repeated alerts. **Risks:** too many alerts. **Depends on:** phase 1.
- **PS:** objectives 1, 6. **Accepted when:** "stopped with no owner" is always zero.

### 10. Enterprise readiness: P3 for the finale, size XL

- **Objective:** a supervised pilot.
- **Backend:** SSO, regions, delegation, reconciliation. **Frontend:** administration. **Database:** entities and dated records. **Integration:** one real connector, HRMS sync.
- **Tests:** load, restore, security review. **Risks:** legal review takes time. **Depends on:** phases 1 to 6.
- **PS:** beyond the brief. **Accepted when:** the order in [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md) is complete.

### 11. Final testing and rehearsal: P0, size M

- **Objective:** a demo that survives questions.
- **Work:** all 21 scenarios, hosted check, backup recording, seeded probation and exit cases, timed extension, prepared answers on cost and law.
- **Backend, frontend, database, integration:** fixes only. **Reuse:** the phase 1 tests.
- **Risks:** the free host sleeps and loses mock data. **Depends on:** everything kept for the finale.
- **PS:** round 3. **Accepted when:** two full rehearsals pass with no workaround.

## Backlog by priority

| Priority | Items |
|---|---|
| P0 | O2, O4, M2, M4, P1, E1, E2, E4, E6, D2, N1 to N6, N8, N17, N19 |
| P1 | H1, O1, O3, O5, O6, M1, M3, M5, M6, E3, E5, D1, D3, A1, A2, X1, X2, X4, N7, N9, N10, N11, N13 to N16, N18, N20, N21, N26, N27, N29 |
| P2 | H2, H4, M7, D4, D5, A3, A4, X3, N12, N22 to N25, N28 |
| P3 | H3, P2, E7, D6, A5 |
