# Future product design

An assessment of five proposals, and the design recommended for each. Nothing here is built. Order and size are in [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md).

| Proposal | Verdict | Reason |
|---|---|---|
| A. Company intelligence | **Sound, but narrow it** | Most of the import already exists in PR 127. Don't build it twice |
| B. Workflow creation and impact preview | **Preview: yes. Full builder: later** | Changes are already safe. HR can't see their effect |
| C. Role-based experience | **Sound, in small steps** | PR 126 has begun. Too many screens at once would hurt |
| D. Proactive operations | **Sound after Phase 1** | It needs due dates and true outcomes to work from |
| E. Employee timeline | **Sound and cheap** | The data already exists |

## The idea that connects them

Relay should answer three questions for anyone: **What needs me? What is happening? Is it really done?** The third is what rival HR tools don't prove, and what Relay doesn't prove yet.

## A. Company intelligence and data import

**Is a ZIP enough?** As a container, yes. As a method, no. The value is in mapping, checking and preview, and Excel or CSV files alone should work too. For a live company a one-off file is only the start, and a regular sync is needed after it.

**Already in PR 127:** ZIP, Excel and CSV; file and column recognition; checks per row; preview; a fingerprint so what is saved is what was reviewed; existing people never changed; decisions never skipped.

| Still missing | Recommendation |
|---|---|
| Departments, locations, grades, holidays | Add. Policies depend on them |
| Policy documents | Import as **source text for answers**. Never turn them into active rules automatically |
| Undo | Mark each created row with its import ID. Allow undo only while nothing else has used the row |
| Where a value came from | Keep import ID, file, row and date per record |
| Readiness report | A checklist in code: people without managers, grades without rules, missing holidays |
| Employee documents | Later. Needs consent and storage decisions |

| Needed first | Optional | Never import |
|---|---|---|
| Employees, managers, grades, locations, joining dates | Leave balances, open hires, applicants, policy documents, holidays | Passwords, full Aadhaar numbers, health data, complaint or POSH files, and people's access roles without review |

**Flow:** upload → recognise → map → check → preview → HR Admin approves → import → readiness report → undo if unused.

AI may **suggest** a column match for a person to confirm. It should not decide one.

## B. Workflow creation, simulation and impact preview

**Reuse:** draft, check, activate and restore already exist in `relay/workflows/editor.py`. The engine already runs with a test clock and mock systems, as the simulation tests and this audit did.

Keep two results apart, always:

| Exact simulation | Estimate |
|---|---|
| Run the draft on made-up cases, with mock systems | Based on past runs |
| "In this case, IT spend approves, and it takes 23 steps" | "About 12 of last month's 40 laptops would have needed approval" |
| Certain for the cases tried | Shown as an estimate, with its sample size |

**Recommended first version:**
1. Show the difference from the live version in plain words. This exists today.
2. Run the draft on a few standard cases: normal, missing document, over the limit, system down.
3. Show who will be asked to do more, and which running work is unaffected.
4. For policy limits, replay past decisions through the new rule and count what changes. The policy engine is deterministic, so this is reliable when the past inputs were stored.

**Later:** start from a template, and let HR describe a workflow in words that AI turns into a **draft**. The normal checks and a person's approval still apply. A drag-and-drop canvas isn't recommended now: large effort, and the live test rewards developer extension.

**Safety:** simulations must never use real connectors, must not write to the real audit chain, and must be labelled.

## C. Role-based experience

**Problems today:** 23 pages mix HR work with platform controls. Tasks use action names. Decisions have no visible result. Some forms can't work for some accounts. Engine words such as "runs" appear in HR screens.

**Recommended navigation**

| HR Operations | HR Admin also gets |
|---|---|
| Home: what needs me | Company setup |
| Hiring | Policies |
| Onboarding | Workflows |
| Employees, with Probation, Leave and Exit inside | Connections |
| Support, with Privacy inside | Control: pause, permissions and audit |
| Insights | |

This differs from the proposed list on purpose. Probation, Exit and Privacy have few cases at a time, so separate workspaces would often be empty. They work better as views on one employee or queue. Add a workspace when volume justifies it.

| Role | First screen |
|---|---|
| Manager | My team: decisions, joiners and leavers |
| Employee | Ask Relay, my data, my requests |
| Joiner | One page: to do, progress, day one |
| IT, Admin, Finance | Their own queue, including outages in their systems |
| Approver | The decision, the person, the reason and the amount |
| Auditor | Audit and evidence, read only |

**Every task should show:** who it's about, what is asked, why Relay stopped, the facts, what each choice will do, and the due date. After the decision, show what happened next.

**Rules:** one source for task text, the workflow file. Keep technical detail behind "Details". Don't build a separate app per role.

## D. Proactive operations

Start with rules, not AI. All of these can be worked out from existing data.

| Signal | Rule | Action |
|---|---|---|
| Joining soon, not ready | Start date within 3 days and a step unfinished | Tell HR and the step's owner |
| Papers missing | Link unused after 24 hours | Remind the joiner |
| Decision late | Past its due date | Remind, then escalate |
| Probation due | 14 days before the end | Ask the manager to prepare |
| Access not confirmed | Exit time passed and account still live | Urgent task for IT |
| Run has no owner | Failed or stopped with no open task | Task for HR. **This should always be zero** |
| Records differ | Nightly comparison | Task for the system's owner |
| Same failure repeats | Three in a day on one connector | One combined incident, not three tasks |

**Needs first:** due dates (M6), an owner for every failure (N2, N3), employee ID on runs (E5) and a small scheduler (N27).

AI may group and summarise later. It shouldn't decide what is urgent.

## E. Employee timeline

One list on the profile: hired, documents accepted, laptop issued, active, role changed, leave, data request, exit.

**Design:** build it when the page is read, from `LifecycleEvent`, `WorkflowRun`, `HumanTask`, `DataRequest` and `LeaveEntry`. Don't store a copy, and don't use the audit log as its source, because that is evidence and not a display.

| Need | Detail |
|---|---|
| Depends on | One employee ID on every run (E5, N15) |
| Roles | Managers see work events. HR sees more. Complaints never appear |
| States | Separate "asked", "decided" and "confirmed" |
| Missing today | Events for the laptop, access removal and record changes |

## What not to build now

- Microservices, a message broker or a vector database. Current volumes don't need them.
- A framework for many cooperating agents. The engine already coordinates work, and more safely.
- AI predictions about attrition or performance. They raise fairness risks, and the data isn't there.
- Full payroll. Connect to one.
- A Teams app before Slack and the web work well.
