# Problem statement compliance

Relay against problem statement 6, [the official text](../problem-statements/PS6-darwinbox-hr.txt). Only that text is treated as mandatory. Evidence and gap IDs are in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) and [GAP_REGISTER.md](GAP_REGISTER.md).

**Status:** *Met*: shown by a run or test. *Partly*: some of it is shown. *Not met*. *Unverified*: can't be shown yet.

## Objectives

| # | Requirement | Current implementation and repo evidence | Verification | Status | Missing | Risk | Action | Accepted when |
|---|---|---|---|---|---|---|---|---|
| 1 | Cross-team work without emails or follow-ups; report the untouched share | `onboarding.v3.yaml`, five set-ups in parallel. Share in `core/cost/metrics.py` | S1, S8 pass. S3, S7c fail | Partly | Finish on screen, handle exceptions, count only true completions | High: share is overstated | O4, N1 to N3, N19 | Onboarding finishes on screen, and the share counts verified results |
| 2 | Add a service line, agent, workflow or integration without core changes; documented model | `definitions/`, `scaffold.py`, `docs/developer-guide.md`, `core-frozen` check | T12, T14 | Met | A worked example; connector auth | Medium: live test is timed | Rehearse; N26 | A new requirement runs live with no `relay/core/` change |
| 3 | Reserved decisions go to a named person; the list is configuration | `baseline.py` floor, `reserved.yaml` additions | S2, S7, S21, C7 | Met | Approvers lack names and amounts. N14 | Medium | E4, E6, N14 | Each approver sees who and what |
| 4 | Versioned, testable, auditable rules | `core/policy`, packs with tests | S21, C7 | Met | One assertion never tests anything (N17) | Medium | N17 | A wrong pay amount is denied in a test |
| 5 | Clean system of record, hire to exit, with roles and audit | `db/models.py`, `core/audit` | S1, chain checks | Partly | No record changes (N16); details lost on override (M4) | High | M4, N16 | A change keeps old value, new value, date and approver |
| 6 | Fail safely; context to a person; no duplicate actions | Tasks, ledger | S8, S10 pass. **S9 gives two laptops.** S13 removes nothing | Partly | N2 to N5, E1 | **Critical: the brief's own example fails** | Phase 1 | S9 and S13 pass |
| 7 | Conversational interface for employees and managers | Web chat, Slack, Discord, WhatsApp | S15, S16. Real chat services not run | Partly | HR can't reply (A1); managers can do little in chat | Medium | A1, N13 | An asker gets HR's reply in the same chat |
| 8 | Cost, automation, cycle time and escalation on a dashboard | Insights, `/metrics/summary` | S13 shows false success counted | Partly | Hosting, projection, real prices | High: 15% of the score | N19, N20, N21 | All four shown from labelled, real runs |

## Guardrails

| Requirement | Current implementation | Verification | Status | Missing or risk | Action |
|---|---|---|---|---|---|
| No agent completes a reserved decision | Floor in code; agents never get `ALLOW` | S2, S7, C7 | Met | None found | Keep a live attempt in the demo |
| Resignation, release date, buyout | Manager decides | S12 | Met | No name on the task | E4 |
| Final hiring, offer, pay | Reserved | S2, T8 | Partly | Direct hires skip the final decision | N14 |
| Termination, discipline, PIP | Reserved in policy | C7 | Partly | No workflow uses them | Defer. State it plainly |
| Salary, grade or role change | Reserved in policy | C7 | Partly | No journey (N16) | N16 |
| POSH, grievance, whistleblower: route only | Keyword check before AI, `ROUTE_ONLY` | S16 | Met | Wording the keywords miss is a risk | Add examples to the tests |
| Statutory filing and payroll sign-off | Reserved. Settlement uses it | S12 | Partly | Finance signs without name or amounts | E6 |
| DPDP: purpose limits and consent | Checked per action | T1 | Partly | Can't withdraw (D3); refusal breaks the run (N3) | D3, N3 |
| DPDP: retention | `retention.yaml`, clean-up workflows | Tests | Partly | Not scheduled | N27 |
| DPDP: access and correction | `data_request.v2.yaml` | S17, S18 | **Not met** | The person can't see their data, and corrections aren't made | D1, D2 |
| Show what PII reaches a model and where; mask it | Gateway, `docs/pii-inventory.md`, Audit page | C1, code | Partly | Names in free text | N21 |
| Fair hiring | Blind reading, quoted scores, human rejection | S2 | Met | No bias test | Small labelled check |
| Explainability | Inputs, versions, model and reason on each event | S1, S21 | Met | The Audit page fix isn't deployed | Deploy when approved |
| Agent limited to its principal's rights | Principal and allowlist both needed | C7 | Met | None found | None |
| Kill switch | Checked at each step | S20 | Met | None found | None |
| Labour law as rules | `labour_rules.yaml`, `relay/rules` | C1, S12 | Partly | Sample values; PF at exit (N12) | Ask HR or legal to confirm |

Having code for DPDP or labour law does not show legal compliance. That needs a qualified person.

## Cost and model rule

| Requirement | Current implementation | Status | Missing | Action |
|---|---|---|---|---|
| INR per completed workflow from real runs on the synthetic dataset | Cost per call is recorded, at mock prices | Partly | Real provider figures | N21 |
| Monthly projection at TBO's volumes | Code exists; volumes are empty | Not met | TBO's volumes | Ask TBO. Show a labelled sample until then |
| Right tool for each step | Most steps use rules or connectors | Met | Rewording by AI adds little | See [AI_AND_COST_AUDIT.md](AI_AND_COST_AUDIT.md) |
| Small model first, with a measured threshold | Two tiers and thresholds | Partly | No real model was measured | N21, N22 |
| Provider change is configuration | `config/models.yaml` | Met | None | Show it live |
| Count hosting, GPU and inference | `infra_costs.yaml` has ₹2,160 a month | Partly | Not in cost per workflow | N20 |

## Submission and competition rules

| Requirement | Status | Note |
|---|---|---|
| Demo on the synthetic dataset and provided mock interfaces | **Unverified** | `seed/tbo_starter_kit` is empty. Relay uses its own data and mocks |
| README and setup steps | Met | Some claims are too strong (N29) |
| Measured cost and automation figures | Partly | Mock prices; false completions included |
| Developer guide | Met | Add a worked example |
| Synthetic data only | Met | The demo database holds made-up people |
| Open-source licences listed | Partly | The README asks for versions to be checked before submission |
| AI assistants disclosed | Partly | README says "a two-person team" in the audited branch. `main` names three members |
| Clean commit history and individual contribution | Met | Five author names on `main`, from three team members |

## Judging criteria

Bands, not scores. A number would suggest precision the evidence doesn't support.

| Criterion | Weight | Today | Why | What moves it most |
|---|---|---|---|---|
| Governance and compliance | 20% | **Strong, with one serious hole** | Floor, policy tests, audit chain and kill switch all hold. Data rights are not carried out, and exits can leave access live | E1, D2 |
| Extensibility and architecture | 20% | **Strong** | New steps, workflows and connectors need no core change | A rehearsed live extension |
| Automation depth | 20% | **Moderate** | The normal path is impressive. Exceptions end badly, and one step needs the API | N1 to N3, O4 |
| Cost efficiency | 15% | **Weak to moderate** | Right design, little real measurement | N20, N21 |
| Engineering quality | 15% | **Moderate to strong** | Typed, tested and crash-safe. A repeated event orders two laptops | N4 |
| Experience and demo | 10% | **Moderate** | Clean console. No joiner side, unclear tasks | O4, E4, X1 |

## Disqualification and credibility risks

| Risk | Assessment |
|---|---|
| An agent completes a reserved decision | No case found. N14 is the closest: a person still approves the offer |
| Real personal data | None found in the repo |
| The demo doesn't use TBO's interfaces | **Open.** Ask TBO about the starter kit now |
| A judge repeats an event | **Would show two laptops today** |
| A judge asks whether access was removed | **Could show a false pass today** |
| A judge asks for the real cost | No real figure exists |

## Live extension readiness

The live test gives a new requirement and a time limit. **Core change** means a change in `relay/core/`.

| Example | Reuse | Files to change | Core | DB | Integration | Effort | Likely failure | Missing docs | Test |
|---|---|---|---|---|---|---|---|---|---|
| Remote laptop delivery | Laptop order, `assets`, upload consent | New workflow, courier connector, `rbac.yaml` | No | Small: delivery address | New mock | M | Address is personal data and needs a purpose | Adding a personal field | Simulation, outage |
| Grade-based approval | `approvals.yaml` | New `onboarding` version that sends `grade`, one rule, tests | No | No | No | S | Changing policy alone is blocked (T13) | Which facts each step sends | Policy test, S7 |
| Department transfer | Human step, lifecycle events, scaffold | New workflow, one rule, `rbac.yaml` | No | No for a simple move | Directory update | M | Nothing edits an employee today (N16) | Writing a rule that changes a record | Simulation |
| Mandatory security orientation | Editor "check" block | None. Done in the console | No | No | No | S | Placed after the acknowledgement, it waits on O4 | How to make a step required | T12 |
| New outside connector | Scaffold, `HttpConnector` | Manifest, mock, `rbac.yaml` | No | No | New mock | S | No authentication (N26) | Auth | Connector tests, `X-Fault` |
| Regional leave policy | Leave rules, `Employee.location` | `labour_rules.yaml`, `rules/leave.py`, passages | No | No, if location is enough | No | M | Tables have no region; chat reads the shipped file (N18) | Rule table format | Rule and policy tests |
| Approval escalation after a deadline | `sla` on a step | Workflow version, or the editor | No | No | No | S | An escalation task opens, but the original task shows no due date | SLA on human steps | Clock simulation |
| New required document | Upload page, extractor | `upload/page.tsx`, category, extractor, workflow | No | Small: new category | No | M | Nothing enforces "required" (N1) | Document checklist | S3 |

**What would help most before the finale:** fix N1 and N16 so the two commonest HR requests are configuration, write one worked example per type, and rehearse against a clock.

## Mandatory or not

- **Mandatory and not yet met:** outcomes in objectives 1, 6 and 8, access and correction rights, monthly projection.
- **Improves the score:** joiner page, result after each decision, extension rehearsal, real-model evaluation.
- **Enterprise, beyond the brief:** SSO, legal entities, real connectors, reconciliation.
- **Can wait:** careers page, company intelligence beyond import, a visual workflow builder, Teams.
