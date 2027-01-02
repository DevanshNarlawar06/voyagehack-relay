# Architecture audit

**Verdict:** keep this architecture. It is a well-separated single application with a small, typed workflow engine. Nothing found justifies a rewrite, a second database, a message broker, a vector store or an agent framework. The needed changes are about outcomes, ownership and identity.

## Shape

```mermaid
flowchart TB
  web["Web console (Next.js)"] --> api["API (FastAPI)<br/>relay/api"]
  joiner["Joiner upload page"] --> api
  chat["Slack, Discord, WhatsApp"] --> api
  api --> pg[("PostgreSQL 16<br/>records, queue, ledger,<br/>audit, cost")]
  worker["Engine workers<br/>relay/core/engine"] --> pg
  worker --> policy["Policy engine<br/>relay/core/policy"]
  worker --> rules["Rules in code<br/>relay/rules"]
  worker --> conn["Connectors + ledger<br/>relay/connectors"]
  worker --> skills["Skills<br/>relay/skills"]
  skills --> router["Model router + PII gateway<br/>relay/models"]
  router --> model["Offline mock or Gemini"]
  conn --> mocks["Eight simulated systems<br/>mocks/"]
```

## One step, start to finish

```mermaid
sequenceDiagram
  participant W as Worker
  participant DB as PostgreSQL
  participant P as Policy engine
  participant C as Connector
  participant X as Outside system
  W->>DB: Lease a ready step (SKIP LOCKED, 30 s)
  W->>P: authorize(action, actor, subject)
  P->>DB: Save the decision
  alt Needs a person
    W->>DB: Open a task and stop
  else Denied
    W->>DB: Mark the step failed (no task: N3)
  else Allowed
    W->>DB: Record the intent in the ledger
    W->>C: Run with an idempotency key
    C->>X: HTTP call
    X-->>C: Result
    W->>DB: Save result, audit event and cost together
  end
  W->>DB: Ready the next steps
```

## Data flow for onboarding

1. An approved offer calls `POST /hires/{ref}/onboarding` or `POST /events`. The engine checks the recorded approval and creates a `WorkflowRun` with a fixed definition version.
2. `create_prehire` creates `Person` and `Employee`. A signed 72-hour link goes out through the `notify` mock.
3. The upload stores encrypted files and supplied text. `document_extractor` returns sealed fields.
4. `cross_check_identity` compares them and saves PAN, bank and Aadhaar details **only if everything matches**.
5. Five connector branches run in parallel, each with a ledger row.
6. The run waits for the policy acknowledgement, then `readiness_gate` sets the employee active and starts the probation run.

The weak points are step 1 (no duplicate guard on `/events`), step 4 (an override skips the save) and step 6 (no screen).

## Component review: what works

| Component | What it does and how | Who depends on it | Correct today |
|---|---|---|---|
| API, `relay/api` | FastAPI routes, Pydantic schemas, role check per route | Web, chat, joiner | Thin routes, typed errors, scoped access |
| Web, `web/` | 23 pages over a typed client | All console users | Clear layout, strict types |
| Database, `relay/db` | SQLAlchemy models, 12 migrations, encrypted columns | Everything | One transaction covers state, audit and cost |
| Employee model | `Person` and `Employee`, plus `LifecycleEvent` | All journeys | Identity is separate from employment |
| Engine, `core/engine` | Leased steps, retries, timers, tasks | All runs | Recovers from crashes (S10, C3) |
| Workflow files, `core/dsl`, `core/registry` | Versioned YAML with CEL, validated | Engine, editor | Running work keeps its version |
| Policy, `core/policy` | Kill switch, role, consent, reserved, approvals, confidence, statute | Every step and route | Fails closed. Tests gate activation (S21) |
| Rules, `relay/rules` | Dates, notice, gratuity, leave, identity | Workflows | Deterministic and tested |
| Human tasks | Named role or person, decision recorded | Inbox, chat | Wrong roles refused (S7) |
| Sign-in | Demo accounts, signed token | Web | Roles enforced on the server |
| Connectors, `relay/connectors` | YAML manifest, one HTTP client, ledger | Provisioning, exit | Timeout after commit stays exactly once (S8) |
| Skills, `relay/skills` | Typed input and output, allowlist | Workflows, chat | Every skill works without AI |
| Router and PII gateway, `relay/models` | Masks, routes by tier, validates, records cost | Skills | One doorway to models, enforced by import rules |
| Retrieval, `skills/retrieval.py` | BM25 over about 11 passages | Ask Relay | Right size for the content; cites sources |
| Documents, `api/uploads.py` | Type check, encryption, signed links | Onboarding | Files checked by content, not name |
| Audit, `core/audit` | Append-only hash chain | Auditor | Verified in every run checked |
| Cost and metrics, `core/cost` | Cost event per call | Insights | Per-run figures come from real rows |
| Evaluation, `relay/evaluation` | Six checks per finished run | Runs, Insights | Rules, duplicates and privacy checks are useful |
| Deployment and CI | Docker, Render, Vercel, GitHub Actions | Team | CI covers types, tests, crash test and browser tests |

## Component review: what needs work

"Reuse" means keep the component. None should be replaced.

| Component | Incomplete | Hardcoded or simulated | Change needed | Future limit |
|---|---|---|---|---|
| API | No employee edits, no paging, no event key | List limit 200 | N4, N16, N28 | Rate limits are in memory, so one server only |
| Web | No joiner pages, no result after a decision | Upload categories in `upload/page.tsx` | O4, O6, X1 | Polling for updates |
| Database | No effective dates, legal entity or outside-system IDs on the record | None | Additive columns and tables | Fine for TBO's size. Audit table will need partitions |
| Employee model | One value per field, no history except events | Code prefix `TBO` in `rules/hr.py` | N16, org structure | Payroll history needs effective dates |
| Engine | Denied and rejected steps have no owner; failure path ignores the lease | Outage owner is always `hr_ops` | N2, N3, N7, N23 | 1,408 lines in one file. Split by concern when next changed, not before |
| Workflow files | No "cancel on event", no required outcome, no sub-workflow | None | P1, E2 | Long parallel flows are hard to read |
| Policy | No region, entity or employment type in rule tables | Values are placeholders | Region support | Rule growth needs search and ownership |
| Rules | Pay check always true; name rules assume a surname | `ctc_matches_offer` | N17, N9 | None seen |
| Human tasks | No due date, subject, reassign or delegation | Same three options for every exception | E4, M6, N11 | Large teams need queues |
| Sign-in | No SSO or session revocation | Shared demo code | N25 | Blocks any company pilot |
| Connectors | No authentication, circuit breaker or reconciliation | Eight mock systems | N26, N24, E3 | New client per call |
| Skills | No real-model results | Mock answers | N21 | None seen |
| Router and gateway | Names in free text not masked; no spend cap | Mock prices | N21 | Regex will miss unusual formats |
| Retrieval | Reads the shipped file, not the active policy | File path | N18, A3 | Move to Postgres text search past a few hundred passages. No vector store yet |
| Documents | No OCR, viewer, replacement or durable storage | `sidecar` engine | O1, O3, M2 | Local disk |
| Audit | Can't prove an outside change happened | None | E2 | Export for long-term storage |
| Cost and metrics | No hosting cost, projection or false-completion rate | Mock prices, null volumes | N19, N20 | None seen |
| Evaluation | Accepts conditional skips as success | None | E2 | Needs outcomes declared per workflow |
| Scheduling | Timers work, but there are no recurring jobs | None | N27, N24 | A small scheduler in the worker is enough |
| Deployment | One free service runs everything | None | Durable disk, separate worker | Not suited to real data |

## Boundaries that hold

Three import rules pass in CI: only connectors use `httpx`, only the router uses `litellm`, and core does not import features. The `core-frozen` check runs only on extension branches, so it does not protect `main` in general.

## Design decisions to keep

- **One database.** It is why state, audit and cost never disagree.
- **Workflows as files.** T14 and T12 show that it extends.
- **A hard floor for reserved decisions in code.** The brief also wants HR to configure the list. Relay does both: HR can add, never remove.
- **Rules before AI.** It fits the cost rule.

## Design decisions to correct

1. **Define "done".** Each workflow should declare the outcomes that must be true, and the engine should not close the run until they are. This is the most valuable single change.
2. **Give every stop an owner.** Failed, denied and rejected work must leave a task.
3. **Put one employee ID on every run.** This fixes names, manager access, duplicate runs and cleanup at exit.
4. **Use the deadlines that already exist in configuration.**
