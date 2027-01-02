# Phase 1 implementation report

2 January 2027. Branch `n/phase-1-reliability`, local only. Nothing was merged to `main`, pushed or deployed.

## What was wrong

Phase 0 found one cause behind most serious faults: **Relay treated a finished step as a finished result.** It marked people as having left while their accounts were never found, called unread documents verified, and recorded decisions that changed nothing. Its own evaluation then passed those runs. Three more causes: refused work had no owner, runs weren't tied to one employee, and tasks didn't say enough to decide.

## What was built

| Area | Change | Main files |
|---|---|---|
| One run per event | Workflows declare what makes them unique. A lock and a unique index enforce it. A repeat returns the first run and is audited | `relay/core/engine/engine.py`, migration 0013 |
| Owned problems | A stopped step becomes a task with an owner, due date and real choices: ask again, choose another, try again, record an exception, stop | `relay/core/engine/`, `problem:` in workflow files |
| Checked results | Workflows declare the results they promise. They are checked before a run may complete | `relay/core/engine/outcomes.py`, `outcomes:` in workflow files |
| Decisions that act | Probation, corrections and erasure change the record, or stay open | `relay/rules/hr.py`, `relay/rules/` |
| Tasks people can use | Name, facts, choices with effects, hidden details on request, and the result afterwards | `relay/api/task_packet.py`, `web/components/task-parts.tsx` |
| Joiner's link | Says what is still needed, and takes policy acknowledgement. HR can issue a new one | `web/app/upload/page.tsx` |
| Lasting simulated systems | Records kept in a small file | `mocks/` |
| Honest evaluation | Looks results up again in the outside systems | `relay/evaluation/` |

New workflow versions: onboarding 4, exit 4, probation 2, data request 3, hiring 2, and a new one for laptops not returned (asset recovery 1). Older versions stay, so open runs are unaffected.

## Changes to `relay/core/`

The engine, workflow model, policy texts and metrics changed. Kept as they were: no AI in the orchestrator, `authorize()` before every step, the fixed floor for reserved decisions, connectors as the only way out, and the hash-chained audit trail. The import rules that enforce this still pass.

**Teammates have not been told yet.** The protocol announces core changes by posting to `main`, which needs your approval.

## Other open work

| PR | State | What it means |
|---|---|---|
| 126, calmer console | Merged to `main` by a teammate during this phase | Included here. The inbox was the only conflict |
| 128, a browser test fix | Merged to `main` since | Not in this branch. Merges cleanly |
| 127, people import | Open | **Conflicts in 8 files**: `definitions/console/workflows.yaml`, `relay/api/chat.py`, `relay/api/routers.py`, `relay/rules/exit.py`, `relay/rules/hr.py`, and the web files `hires/page.tsx`, `upload/page.tsx`, `lib/api.ts`. Inspected, not run or merged |

PR 127 also builds its own policy page and its own joiner link (`/sign-in-link`, ours is `/link`). The team should keep one of each. Its rewrite of `draft_offer` has to keep the check that stops a second open offer. Whichever branch merges second needs a careful merge and a full test run.

## Commits

| Commit | What |
|---|---|
| `875ea69` | Phase 0 documents |
| `e42de96` | Simulated systems keep their records |
| `b3ce192` | One run per event, owned problems, checked results |
| `9d8624d` | Evaluation |
| `efd6ceb` | Task API |
| `e287e42` | Journey tests |
| `2b77c14` | New joiner link, names instead of ids |
| `ffe4896` | Task and result screens |
| `03ff8b7` | Local merge of `main`, with PR 126 |
| `cf3986b`, `3ca869a` | Own data copy, browser journeys |
| `35d28bf`, `ede638b` | README wording, reason for refusing an erasure |
