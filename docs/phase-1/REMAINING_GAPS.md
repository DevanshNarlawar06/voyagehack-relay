# Remaining gaps

What Relay still can't do after Phase 1. IDs are from [the gap register](../audit/GAP_REGISTER.md).

## Most likely to be noticed by a jury

| Gap | What happens today |
|---|---|
| O1 Relay can't read real documents | HR checks them by eye and types the details. This is the biggest gap for a product called AI-native |
| O3 HR can't open an uploaded document in Relay | HR has nothing on screen to check against. PR 127 has a viewer |
| H1 No offer letter and no acceptance | HR starts onboarding after pay approval, without a recorded yes from the candidate |
| A1 HR can't reply to a question | "Mark as handled" closes it. The person gets no answer |
| X4 No real email | Messages reach a simulated service. HR has to send joiner links by hand |
| N24, and a screen for outside systems | There is no page that shows what the outside systems hold. The guide uses a command |

## Correctness limits to know about

| Limit | Detail |
|---|---|
| Acting only once | Depends on the outside system honouring the key Relay sends, or letting Relay look first. The simulated ones do |
| Same person | Recognised by personal email and name. Someone who uses a new email is treated as a new person |
| Active before the joining date | A joiner becomes active when everything is set up, even if they start next month |
| N12 Provident fund | Stays open after an exit. The right treatment needs HR or legal to decide |
| N13 "I resign" in chat | Starts an exit at once. A manager still has to accept it |
| N14 Direct hires | HR can add a hire without a recorded hiring decision |
| N18 Ask Relay | Reads the rules file that ships with Relay, not a version HR changed |
| D3 Consent | Can't be withdrawn later |
| Erasure | Covers Relay's own records. Outside systems are a task for a person |
| Hosted demo | Its simulated systems still forget on a restart |
| Old runs | Finish under the old rules |

## Placeholders TBO has to confirm

These are settings, not facts about TBO or the law:

- which documents and consents a joiner must give (`definitions/tables/onboarding_requirements.yaml`)
- retention periods, which decide what an erasure keeps
- notice periods, settlement and provident fund rules
- due dates and who each problem goes to

## Also open

| Area | Gaps |
|---|---|
| Hiring | H2 calendars, H3 applying online, H4 scanned resumes |
| Joiner | O6 no page of their own |
| Ask Relay | A3 few topics, A4 probation leave, A5 suggestions disappear |
| Privacy | D6 role accounts see a form that fails. D1 identity numbers are listed, not shown |
| Running it | N16 changing an employee's record, N20 cost figures, N21 Gemini never evaluated, N22 old intake report, N25 single sign-on, N26 connector sign-in, N27 clean-up not scheduled, N28 paging, X2 notifications |
| Demo only | P2, E7 real waiting times. The guide's helpers use past dates |

## Recommended next phase

**Documents people can see and Relay can read (O1, O3), with PR 127 merged first.** It closes the most visible gap, and PR 127 already has the viewer. Then H1 (offer acceptance) and A1 (HR replies), which each complete a journey that now stops halfway.

Needed from you first: the finale date, and a decision on how PR 127 and this branch come together.
