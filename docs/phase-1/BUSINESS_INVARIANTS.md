# Business invariants

What must always be true in Relay after Phase 1, where the rule lives, and which test breaks if it stops being true. Tests are in `tests/simulation/test_journey_*.py` unless a path is given.

## Identity and duplicates

| # | Always true | Where it is enforced | Proof |
|---|---|---|---|
| 1 | One accepted offer has at most one onboarding that is open or finished | `unique:` in the workflow file, `business_key` with a unique index (migration 0013), and a lock while starting | `the_same_offer_never_starts_two_onboardings`, `an_event_delivered_at_once_by_many_starts_one_run` (8 threads) |
| 2 | One employment has at most one exit | Same, keyed on the employee code | `two_resignations_are_one_exit` |
| 3 | One person can't hold two open offers, or an offer and an open employment | `hiring_routes.py` and `create_prehire` | `one_person_cannot_have_two_open_offers` |
| 4 | Someone who left can be hired again, with a new employment and code. The old record is untouched | `create_prehire` looks at the offer, not the person | `someone_who_left_can_be_hired_again` |
| 5 | A delivery id (`event_id`) is used once. The same id with other content is refused (409) | `event_receipts` table | `an_event_id_is_used_once_and_never_for_something_else` |
| 6 | Every duplicate Relay refuses is on the audit trail | `run.duplicate_prevented` | Tests 1 and 2 |
| 7 | A stopped onboarding can be started again. What was already set up is found, not ordered twice | Connector operations look before they create | `an_onboarding_that_was_stopped_can_start_again_without_repeating_anything` |
| 8 | A worker that lost its lease can't change the step | Lease owner is checked before writing | `a_late_worker_cannot_fail_a_step_another_has_taken` |

**Limit.** Relay sends the same key with every retry and looks before it creates. Whether an outside system really acts once depends on that system honouring the key or letting Relay look. The simulated systems do. A real one has to be checked when it is connected.

## Finishing

| # | Always true | Where it is enforced | Proof |
|---|---|---|---|
| 9 | A workflow completes only when every result it promises is confirmed, or a named person recorded an exception with a reason | `outcomes:` in the workflow file, `relay/core/engine/outcomes.py` | `a_clean_joiner_is_set_up_once_everywhere_and_verified`, `payroll_that_keeps_another_amount_stops_the_onboarding` |
| 10 | Nothing is set up for a joiner until the required documents, consents and details are there | `check_submission` and `cross_check` in `onboarding.v4.yaml`; the list is `definitions/tables/onboarding_requirements.yaml` | `missing_documents_go_back_to_the_joiner_before_anything_is_set_up` |
| 11 | A refused consent is never overridden. Only the joiner can give it | No such option is offered, and the API refuses it | `a_refused_consent_cannot_be_passed_as_an_exception` |
| 12 | A document nobody read is never called verified | `record_verification` keeps "verified" and "accepted by a person" apart | `unread_documents_are_never_called_verified` |
| 13 | Nobody is marked as having left while their account, card or payroll record is missing or still open | `exit.v4.yaml` | `a_missing_record_is_a_task_and_never_taken_as_done` |
| 14 | A laptop that is still out doesn't hold up the exit. It becomes its own case with an owner | `asset_recovery.v1.yaml` | `a_laptop_still_out_does_not_hold_up_the_exit_but_stays_open` |
| 15 | When someone leaves, their open probation review and onboarding close | `closes:` in `exit.v4.yaml` | `leaving_closes_the_probation_review` |

## Decisions and people

| # | Always true | Where it is enforced | Proof |
|---|---|---|---|
| 16 | A reserved decision is made by a person in the right role, never by an agent or the system | `relay/core/policy/baseline.py`, unchanged by this phase | `tests/policy/` |
| 17 | A decision counts once. A second one is refused | Task row lock | `a_decision_counts_once` |
| 18 | An approved decision changes the record, or stays open with an owner for the part Relay can't do | `apply_decision`, `apply_correction`, `carry_out_erasure`, then `finish_by_hand` | `an_approved_correction_changes_the_record`, `what_cannot_be_done_is_not_called_done` |
| 19 | Every stop has an owner, a due date and a way to go on | Problem tasks in the engine, `sla_defaults` in `config/app.yaml` | `an_outage_is_owned_and_recovered_without_a_second_laptop` and others |
| 20 | Retry is not offered when nothing could have changed | `problem.options` in each workflow | `a_wrong_document_can_be_replaced` |
| 21 | A confidential report never names anyone in a task list | `task_subject` in `relay/api/views.py` | `a_confidential_complaint_names_nobody_in_the_queue` |
| 22 | Encrypted details are shown only on request, to the person deciding, and each look is recorded | `POST /tasks/{id}/reveal` | `an_approved_correction_changes_the_record` |

## Evidence

| # | Always true | Where it is enforced | Proof |
|---|---|---|---|
| 23 | "Could not be checked" is never reported as a pass | `relay/evaluation/` | `a_system_that_does_not_answer_is_never_a_pass` |
| 24 | Finished runs and verified runs are counted apart | `relay/core/cost/metrics.py` | `metrics_tell_finished_from_verified` |
| 25 | The audit trail is append-only and its chain verifies | Unchanged | Most journey tests end by checking it |
