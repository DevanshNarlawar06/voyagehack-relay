# Migration and recovery

## What changes in the database

Migration `0013_reliability.py` adds columns and one table (`event_receipts`). It deletes nothing. It links existing runs to their employee and gives them their business key where the match is certain. If an old duplicate exists, the first run gets the key and the others are left as they are.

**Tested on a copy of the local demo database** (59 runs, 802 steps, 4,858 audit events): every row was kept, the new workflow versions became active, and the audit chain still verified. The runs that were open carried on under the new code for 200 simulated days without an error. The demo database itself has **not** been migrated.

## Before upgrading any environment

1. Back up. For the local demo:
   ```powershell
   docker exec voyagehack-relay-postgres-1 pg_dump -U relay -Fc relay -f /tmp/before-phase-1.dump
   ```
   ```powershell
   docker cp voyagehack-relay-postgres-1:/tmp/before-phase-1.dump backups/
   ```
2. Deploy the API, workers, simulated systems and web console **together**. The new console calls endpoints the old API doesn't have.
3. Run `relay db upgrade` before the workers start. `relay up` does this itself.

## Going back

Restore the backup and start the old code. The migration can be reversed, but that loses the record of which events were already received, so a repeated event could then start a second run. Prefer the backup.

## Things to know

- **Old runs keep their old version.** A run that was open before the upgrade finishes under the rules it began with. For example, a probation decision on an old review still changes nothing. Start new runs for testing and for the demo.
- **Workflows HR has customised don't get the fixes.** A version made in the Workflows page (1001 and above) stays live. Someone has to make the change again on the new version. The local demo has none.
- **The simulated systems now keep their records** in a file (`MOCK_STATE_FILE`). In Docker that is the `mockdata` volume. The records they hold today, in memory, are lost when that container is first replaced. Anyone onboarded before that will have "missing" records when they leave, and Relay will now open tasks for them. This is the honest result.
- **The hosted demo (Render, free plan) has no lasting disk**, so its simulated systems still forget on a restart. `render.yaml` was not changed. Don't restart it between an onboarding and an exit.
- **Erasing simulated records is restricted.** `/_control/reset` answers 403 unless `MOCK_TEST_CONTROLS=1`. It is on in the local Docker file and off in the production one.

## When something gets stuck

| What you see | Who acts | What to do |
|---|---|---|
| The joiner has not given everything needed | HR Ops | "Ask the joiner again" sends a new link that says what is missing. A document can also be let go with a reason. A consent can't |
| The documents could not be read | HR Ops | Check them, then type the details on the next task |
| A laptop was refused | IT Ops | Choose another, or record that none is needed |
| An outside system is down | The team that owns it | Relay retries by itself first. Then "Try again" on the task. It looks before it creates |
| A leaver's account, card, laptop or payroll record can't be found | IT, Admin or Finance | Put the record right and try again, or record an exception with a reason |
| A leaver has no manager | HR Admin | Choose who should accept |
| A whole run was stopped | HR Ops | A follow-up task lists what was already set up. New hires shows "Start again" |
| The evaluation says "could not be checked" | HR Ops | The system didn't answer. Look at it, then mark the run as reviewed |

Repeating any of these is safe. A decision counts once, and work already done is found and not repeated.

## A mistake made during this phase

On 2 January 2027 an existing test started the API against the live local demo database and registered six new workflow versions there, which retired the five in use. No run used them. They were removed and the old versions put back the same day, after a backup (`backups/db-before-definition-repair-20270102.dump`, not in git). The test now uses a database of its own.
