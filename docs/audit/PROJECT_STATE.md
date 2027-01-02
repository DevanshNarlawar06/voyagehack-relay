# Project state

Read this first. Updated 2 January 2027.

## Where things stand

| Phase | State |
|---|---|
| 0. Audit | **Complete** |
| 1. Reliability and true outcomes | **Built and tested** on the local branch `n/phase-1-reliability`. Not merged, pushed or deployed. Waiting for the user's own test. Start at [the implementation report](../phase-1/IMPLEMENTATION_REPORT.md) |
| 2 to 11 | Proposed order only |

## Audit passes

| Pass | State | Output |
|---|---|---|
| Repository and architecture | Done | [CURRENT_PRODUCT.md](CURRENT_PRODUCT.md), [ARCHITECTURE_AUDIT.md](ARCHITECTURE_AUDIT.md) |
| Automated checks | Done, except the local web build and Playwright | [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) |
| 21 scenarios and 17 extra probes | Done | [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) |
| 41 earlier gaps, and new ones | Done: 41 still present, 29 new | [GAP_REGISTER.md](GAP_REGISTER.md) |
| Journeys | Done | [USER_JOURNEY_AUDIT.md](USER_JOURNEY_AUDIT.md) |
| Problem statement | Done | [PS_COMPLIANCE_MATRIX.md](PS_COMPLIANCE_MATRIX.md) |
| Enterprise, AI and cost | Done | [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md), [AI_AND_COST_AUDIT.md](AI_AND_COST_AUDIT.md) |
| Proposals and plan | Done | [FUTURE_PRODUCT_DESIGN.md](FUTURE_PRODUCT_DESIGN.md), [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), [PHASE_1_IMPLEMENTATION_PLAN.md](PHASE_1_IMPLEMENTATION_PLAN.md) |

## After Phase 1

- PR 126 is merged to `main` and included in the branch. PR 127 is open and conflicts with it in 8 files.
- The local demo database is still on the old schema (0012). Upgrade steps: [MIGRATION_AND_RECOVERY.md](../phase-1/MIGRATION_AND_RECOVERY.md).
- Teammates have not been told about the changes to `relay/core/`.
- What is left: [REMAINING_GAPS.md](../phase-1/REMAINING_GAPS.md).

## Facts from the Phase 0 audit (kept as written)

- Audited code: `5b82f1e`, the same as `main` at `b7973d4` apart from README and the collaboration log.
- PR 126 (console) and PR 127 (import) are open. Neither was run in this audit.
- The PR 125 backend change is not deployed to the hosted demo.
- The scenario scripts were temporary. Phase 1 recreates them as tests.
- Restarting the mocks erases every outside record. Don't restart between onboarding and exit in a demo.

## Assumptions

- The problem statement text in the repo is the official and current version.
- TBO's starter kit and volumes have not arrived, because their folders and settings are empty.
- Sizes are relative, for one developer who knows the code.

## Decisions needed

Answered since: 1 (yes) and 5 (offline for Phase 1). The finale date, and TBO's kit, are still unknown.

1. Is the Phase 1 scope right, including changes to `relay/core/`?
2. When is the finale? It decides how many phases fit.
3. Should PR 126 and PR 127 merge before Phase 1?
4. Has TBO shared its starter kit and volumes? If not, who will ask?
5. Should the finale demo use Gemini, or run offline? Evaluating Gemini may cost money.
6. Who can confirm the legal points: retention, consent, PF and gratuity?

## Log

| Date | Event |
|---|---|
| 2 Jan 2027 | Phase 0 completed. Only `docs/audit/` was added. Nothing was committed |
| 2 Jan 2027 | Phase 1 approved, including changes to `relay/core/`. PR 126 merged by a teammate |
| 2 Jan 2027 | Phase 1 built and tested: 18 of 21 scenarios pass, 3 partial, no false evaluation passes |
