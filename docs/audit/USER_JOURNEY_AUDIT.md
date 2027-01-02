# User journey audit

How each journey works for the people in it. Evidence IDs are in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md), and fixes are in [GAP_REGISTER.md](GAP_REGISTER.md).

## Summary

| Journey | Can it be finished on screen? | Is the result achieved? | Is the result checked? |
|---|---|---|---|
| A. Hiring | Yes | Mostly. Ends at pay approval, not acceptance | No |
| B. Onboarding | **No.** The acknowledgement needs the API | Yes on the normal path. No with missing papers, a refusal or a rejection | No |
| C. Probation | Yes, after a real wait | **No.** Nothing changes | No |
| D. Employee support | Yes for known topics | **Partly.** HR can't answer | No |
| E. Record changes | **No.** Not built | No | No |
| F. Exit | Yes | Only when outside records exist | **No**, and it reports a pass |
| G. Data privacy | Yes up to the decision | **No** | **No**, and it reports a pass |

Outside systems are simulated in all seven.

## A. Hiring

**Flow:** HR opens a job and adds an applicant → Relay hides identity, reads and scores the resume → HR shortlists or rejects → Relay books an interview → the manager writes notes, then chooses → HR prepares the offer → the offer approver approves the pay.

| Question | Finding |
|---|---|
| What people see | HR sees a score with quotes. The manager sees notes first, then the score. The applicant gets messages only |
| Automatic | Reading, matching, scoring, booking, messages |
| By people | Shortlist, rejection, notes, final choice, pay approval |
| Where it stops | After pay approval. Nobody asks the candidate to accept (H1) |
| Outside the app | Sending the offer, getting acceptance, fixing clashes |
| A wrong decision | A rejected applicant can't be reopened from the screen. Code review only |
| Outside failure | Interview booking parks with a task, like other connectors |
| Frustration | Typing in applicants; double-booked interviews (T7) |
| Ideal | Apply or import → review → book a free slot → decide → **send offer → accept** → onboarding starts itself |

**Completion:** genuine on screen, up to pay approval.

## B. Preboarding and onboarding

**Flow:** HR starts it → the joiner gets a link, uploads documents and chooses consents → Relay checks identity → account, laptop, card, payroll and PF are set up → buddy, manager brief and day one → the joiner acknowledges policies → active.

| Question | Finding |
|---|---|
| What people see | HR sees run progress. The joiner sees an upload page that says nothing else is needed, which is wrong. The manager can't open the run (T11) |
| Automatic | 22 steps, none needing HR on the normal path (S1) |
| By people | Uploads, acknowledgement, laptop approval when over the limit |
| Where it stops | At acknowledgement: no page, and the link expires in 72 hours (T3) |
| Outside the app | Chasing papers, resending links, telling the joiner about day one |
| A wrong decision | Rejecting the laptop ends the run with the employee half set up (S7c) |
| Outside failure | Good. It parks, retries and never doubles an order within a run (S8) |
| Not achieved when | Papers are missing (S3), unread (S5) or overridden (S4), or payroll consent is refused (T1) |
| Frustration | A joiner who uploads the wrong file can't fix it (S6) |
| Ideal | One joiner page from offer to day one: what we need, what's next, what's ready. HR sees only real exceptions, with both values and the document |

**Completion:** earlier "completed" runs used an API call or script for the last step. This is not yet a genuine on-screen completion.

## C. Probation

**Flow:** onboarding starts a review that waits for the end date → the manager confirms, extends or refers to HR.

| Question | Finding |
|---|---|
| What people see | A task with a date and no name. The employee sees nothing |
| Automatic | Waiting and opening the task |
| By people | The decision |
| Where it stops | At the decision. All three choices only close the run (T17) |
| Outside the app | Updating the record, the letter, the new date, the HR conversation |
| A wrong decision | No effect, because no decision has an effect |
| Outside failure | No outside system is involved |
| Worst case | A manager can confirm someone who has already left (S14) |
| Ideal | Reminder before the date, with feedback → decision → record updated → employee told → an extension opens a new review, a referral opens an HR task |

**Completion:** false. The run finishes and the HR result doesn't happen.

## D. Employee support

**Flow:** an employee asks → confidential topics go straight to a person → Relay answers with a source, or sends the question to HR.

| Question | Finding |
|---|---|
| What people see | A sourced answer, or "someone will get back to you" |
| Automatic | Sorting, searching, quoting the policy |
| By people | HR can only press "Acknowledged" (A1) |
| Where it stops | Every question sent to HR stops there |
| Outside the app | Finding the asker and replying by another channel |
| A wrong decision | Acknowledging closes the question for good |
| Outside failure | With AI off, Relay quotes the passage word for word |
| Risk | "I resign" starts a resignation at once (T16) |
| Frustration | A suggested question isn't answered (S15). Own leave balance goes to HR |
| Ideal | Personal answers from the employee's own record → if not, HR replies in the same chat → repeated questions become new policy entries |

**Completion:** genuine for about six policy topics. False for anything sent to HR.

## E. Employee records and internal changes

There is no journey to audit. No route or screen changes a manager, department, role, grade, location or pay (N16).

| Question | Finding |
|---|---|
| What people see | HR sees a read-only profile with lifecycle events. Managers can't see their team |
| What exists to reuse | Reserved actions for grade, role and pay. `LifecycleEvent` for history |
| Consequence | After day one the record goes out of date. Approvals still go to an old manager, and policy by grade is wrong |
| Related block | A leaver with no manager can't be given one (T6) |
| Ideal | HR or a manager proposes a change with a start date → Relay shows what it affects (approver, notice, laptop, access) → the named approver decides → record, access and payroll change on the date → old value kept |

**Completion:** missing.

## F. Exit

**Flow:** resignation → the manager accepts and may agree a date → Relay works out the last day and sends a handover plan → at 6 pm on the last day it removes access and recovers assets → payroll is told → finance signs off → letter and survey → exited.

| Question | Finding |
|---|---|
| What people see | The manager sees dates without a name, and a broken run link. Finance sees no name or amount |
| Automatic | Dates, handover plan, access, settlement inputs, letter |
| By people | Acceptance, buyout, finance sign-off |
| Where it stops | If nobody accepts, it waits silently (T5) |
| Outside the app | Paying the settlement, PF closure, checking that access is really gone |
| A wrong decision | No withdrawal of a resignation after acceptance. Code review only |
| Outside failure | An outage is handled. **A missing record is treated as nothing to do (S13)** |
| Old workflows | Not cancelled. Probation continues (S14) |
| Repeat requests | Two exits can run, and the second changes the last day (S9) |
| Ideal | One exit per person → both approvers see who and what → access removal **confirmed** by reading it back → anything unconfirmed goes to IT → only then close, cancel other runs and send the letter |

**Completion:** genuine when every record exists (S12). False otherwise.

## G. Data privacy

**Flow:** an employee asks to see, correct or erase data → Relay prepares a copy, or a person decides → the request closes with a message.

| Question | Finding |
|---|---|
| What people see | The employee sees "completed". They can't open their own copy (S17) |
| Automatic | Identity check, copy, closing message |
| By people | HR Ops decides corrections; HR Admin decides erasure |
| Where it stops | At the decision. Nothing is corrected or erased (S18, S19) |
| Outside the app | Every real change, and sending the copy |
| A wrong decision | Erasure can be refused without a reason (D4) |
| Outside failure | No outside system is asked to correct or delete anything |
| Deadlines | 60 days without a decision produced no reminder (T10) |
| Ideal | See my data on screen → propose a correction → HR approves → Relay changes it here and in connected systems → erasure shows what was removed, what was kept and why |

**Completion:** false. Whether this meets the DPDP Act is a legal question, but the product does not currently do what its own message says.

## The same four problems everywhere

1. **Approvers decide without knowing who it's about.**
2. **Nobody sees what their decision caused.**
3. **The system reports success when a step ran, not when the result is true.**
4. **The person the work is for, the joiner, employee or leaver, hears the least.**
