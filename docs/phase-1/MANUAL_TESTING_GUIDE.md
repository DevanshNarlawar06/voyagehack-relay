# Manual testing guide

Twelve things to try yourself. You don't need to read code. Everything runs on your computer with made-up people, offline AI and simulated outside systems.

This uses a **separate test copy**: its own database (`relay_phase1`) and its own simulated systems. Your existing demo data is not touched.

## Set up (once, about two minutes)

Docker Desktop must be running. Open a PowerShell window in the project folder. This is **window 1**. Leave it open.

```powershell
$env:DATABASE_URL = "postgresql+psycopg://relay:relay@127.0.0.1:55432/relay_phase1"
```
```powershell
uv run --no-sync relay db upgrade
```
```powershell
uv run --no-sync relay seed load
```
```powershell
uv run --no-sync relay up --api-port 8010 --mocks-port 9010
```

Wait for "Relay is running". Then stop the web console you may already have open (press Ctrl+C in its window), and open **window 2** in the project's `web` folder:

```powershell
$env:NEXT_PUBLIC_RELAY_API_URL = "http://localhost:8010"
```
```powershell
npm run dev
```

Open <http://localhost:3000>. Open **window 3** in the project folder for the helpers. They show what the outside systems hold, which no screen does yet:

```powershell
. .\docs\phase-1\test-helpers.ps1
```

If PowerShell says scripts are disabled, run `Set-ExecutionPolicy -Scope Process Bypass` in that window first.

**To start over:** press Ctrl+C in window 1 and run these three, then the set-up again.

```powershell
docker exec voyagehack-relay-postgres-1 psql -U relay -d relay -c "DROP DATABASE relay_phase1 WITH (FORCE)"
```
```powershell
docker exec voyagehack-relay-postgres-1 psql -U relay -d relay -c "CREATE DATABASE relay_phase1"
```
```powershell
Remove-Item storage\mocks.db*
```

## Who is who

Choose the person on the sign-in page. To switch, use the sign-out icon at the bottom left.

| Sign in as | Job |
|---|---|
| Asha (HR Ops) | Adds hires, runs onboarding, sorts out problems |
| Vikram (HR Admin) | Erasures, policies, controls |
| Neel (Offer Approver) | Approves pay offers |
| Ira (IT Spend Approver) | Approves expensive laptops |
| IT Ops | Laptops and accounts |
| Mohan (Finance Approver) | Signs final settlements |
| Meera Kulkarni, Neha Singh | Managers who are also employees |

**Documents:** Relay can't read real files yet. Any small PDF or picture works, and HR types in the details. Don't upload a real person's papers.

**How to check evidence** in any scenario: open **More pages > Runs**, choose the person, and press "Show all entries" under Record. After a run ends, the Evaluation card says whether the result was confirmed.

---

## 1. Hire someone, with everything going wrong once

The main test. It takes about ten minutes and covers missing consent, unreadable documents and a refused laptop.

**Start:** a clean set-up.

1. **Asha** > New hires > **Add a new hire**. Name `Zoya Rao`, email `zoya@relay.test`, role `Director`, reports to the **first** person in the list (remember the name), grade **G5**, joining date next month, pay `4200000`. Send for approval.
2. **Neel** > Inbox > Hiring > Zoya > **Approve**. *You should see* a green box: "HR can start onboarding now."
3. **Asha** > New hires > **Start onboarding**. Then press **New link for the joiner** and open that link in a private window. You are now Zoya.
4. As Zoya, add a file for PAN, Aadhaar and bank proof. Tick "Verify my identity" but **not** the salary one. Send.
5. **Asha** > Inbox > Onboarding > "The joiner has not given everything needed". *You should see* "Consent to set up their salary" under Still missing, and **no** button to go on without it.
6. Choose **Ask the joiner again**, and record it.
7. New hires > **New link for the joiner** > open it. *You should see* "We still need". Send the PAN file again with both boxes ticked.
8. **Asha** > Inbox > "The documents could not be read with confidence" > **I have checked them**, with a reason.
9. Next task, "Check the joiner's details" > **Accept and go on**. *You should see* that the button to record it stays grey until the details are filled. Use PAN `ABCPR1234F` (the fifth letter must match the surname), account `123456789012`, IFSC `HDFC0001234`, Aadhaar `4321`, and any adult birth date.
10. **Ira** > Inbox > "Approve a laptop above the normal limit" > **Refuse**. It asks for a reason. *You should see* who has it now: IT Ops.
11. **IT Ops** > Inbox > "This joiner has no laptop yet" > **Choose another laptop** > pick one.
12. **Asha** > New hires > new link again. It now shows **Our policies**. Accept all three.

**Business outcome:** Zoya is active, with exactly one of everything. She shows as active even though her joining date is next month, because Relay activates a joiner when everything is set up.

**Outside systems:** in window 3, run `Find-Person Zoya`, then `Show-Systems` with her code. Each of the five lines says **1** and **active**.

**Evidence:** New hires > Follow onboarding. The Evaluation card says "Result confirmed".

**It has failed if:** the run stops with no task for anyone, a laptop count is 0 or 2, or anything is set up before step 9.

## 2. The same offer twice

**Start:** after step 3 of scenario 1, or any hire whose onboarding has started.

1. **Asha** > New hires. The Start button is gone for that person.
2. Add the same person again, with the same name and email.

**You should see** a refusal that says an offer or employment is already open. `Show-Systems` still says 1 for each.

**It has failed if** a second row for the same person appears with its own onboarding.

## 3. Two resignations

**Start:** any active employee. This uses Zoya from scenario 1.

1. In window 3, run `Send-Resignation` with her code. Run it **again**.

**You should see** "One exit started", then "Already being handled. No second exit was started."

**Evidence:** More pages > Runs shows one exit. More pages > Audit has an entry `run.duplicate_prevented`.

**It has failed if** the two links it prints are different.

## 4. Someone leaves, and everything is closed

**Start:** scenario 3. The helper dates the letter yesterday. If you record a resignation on the Employees page with today as the last day, access is removed at 6 pm.

1. Sign in as Zoya's **manager** > Inbox > Leaving > "Accept this resignation". *You should see* her name, the dates and the reason.
2. Choose **Accept the resignation**, tick "Buyout of the notice period agreed", and record it.
3. **Mohan** > Inbox > "Sign off this final settlement" > **Show encrypted details**. The amounts appear. Sign off.

**You should see** "All done".

**Outside systems:** `Show-Systems` says account **disabled**, laptop **recovered**, card **revoked**, payroll **exiting**. Provident fund stays **active**. That is a known gap, listed in REMAINING_GAPS.

**Employees** page: Zoya is **Exited**.

**It has failed if** she is Exited while any of the first four is still active.

## 5. Someone leaves, but their records can't be found

The most serious Phase 0 fault: Relay used to mark them as gone and report success.

**Start:** sample employees such as Aarav Chopra (`TBO1016`) have no outside records.

1. Run `Send-Resignation TBO1016`.
2. Open the link it prints to see who has to accept. Sign in as that manager and accept it, with the buyout ticked. If HR has the task instead, choose a manager there first.

**You should see** separate tasks: IT Ops has "No work account found for this leaver" and "No laptop found for this leaver". Admin Ops has the card, Finance Ops the payroll record.

**Business outcome:** the person is **not** Exited, and no relieving letter is sent, until each is settled.

3. In one of those tasks choose the exception. It needs a reason.

**Evidence:** after all are settled and finance signs, the evaluation says "Confirmed, with exceptions".

**It has failed if** the exit finishes without these tasks.

## 6. An outside system is down

**Start:** a new hire on grade G2, up to step 9 of scenario 1, but **don't** record step 9 yet.

1. **Vikram** > More pages > Controls > the **assets** row > **Inject**.
2. **Asha** records step 9.
3. Wait about three minutes. Relay tries five times by itself.

**You should see** a task for **IT Ops** to order the laptop. The account, card and payroll are done.

4. **Vikram** > Controls > **Clear faults**. **IT Ops** > the task > **Try again**.

**Outside systems:** exactly one laptop.

**It has failed if** there are two laptops, or HR gets the task instead of IT.

## 7. A probation decision

**Start:** an active employee, for example Ananya Khan (`TBO1019`).

1. In window 3: `Start-Probation TBO1019 "Meera"`
2. **Meera** > Inbox > "Decide on this probation" > **Extend**. It asks for the new date and a reason.

**You should see** what was done, and a new review waiting for the new date.

Try **Confirm** with another person (`TBO1041`). The employee's record says so, and they are told: `Show-Messages relay.test`.

**It has failed if** the decision is recorded but nothing about the employee changes.

## 8. Correct my data

1. **Neha** > More pages > Data requests. Choose **Phone** and type a new number. Press **Correct my data**.
2. **Asha** > Inbox > "Decide on a correction to someone's data". *You should see* that the number is hidden. Press **Show encrypted details**, then approve.

**You should see** "All done", and Neha's request becomes Completed.

3. Do it again with "Something else" and describe it in words. After approval the request stays **In progress**, and HR has a task to do it by hand.

**It has failed if** the second one says Completed before a person has done it.

## 9. See my data

1. **Neha** > Data requests > **See my data**. After a few seconds press **Open the copy**.

**You should see** her own details. Another employee doesn't see this request at all.

## 10. Erase my data

1. **Neha** > Data requests > **Erase my data**, and confirm.
2. **Vikram** > Inbox > the erasure task. *You should see* what would be erased now and what would be kept, and why.
3. Choose **Refuse for now** without a reason. It doesn't let you.

Neha is still employed, so the rules keep nearly everything. Those rules are placeholders until TBO confirms them.

## 11. A confidential complaint

1. **Neha** > Ask Relay > tick "Keep this confidential". Write: `My manager shouts at me every day`.
2. **Asha** > Inbox. *You should not see* it.
3. **Vikram** > Inbox. It is there as "Confidential report", with no name on the list.

**It has failed if** Asha can see it, or a name shows before it is opened.

## 12. A restart in the middle

**Start:** any onboarding that is waiting for someone.

1. In window 1 press Ctrl+C. Run the last set-up command again (with `$env:DATABASE_URL` still set).
2. Carry on with the same person.

**Outside systems:** `Show-Systems` for someone already set up gives the same answer as before the restart.

**It has failed if** records are gone, or anything was ordered twice.

---

## Not testable by hand yet

- **Two documents that disagree.** This needs documents that can be read, so it is covered by automated tests only.
- **Real emails.** Messages go to a simulated service. `Show-Messages` lists them.
- **Anything about the quality of AI answers.** The AI is offline here.

## When you're done

Press Ctrl+C in windows 1 and 2. Your old demo starts again with `npm run dev` in `web` and `$env:NEXT_PUBLIC_RELAY_API_URL = "http://localhost:8000"`. That backend is still the **old version**, and the console is now the new one, so some new screens won't work with it until the demo is upgraded too ([how](MIGRATION_AND_RECOVERY.md)).

Found something? Write it in `data/testing/gaps.md`, as before.
