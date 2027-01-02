# Importing people from another HR system

An HR Admin can move a company into Relay from **More pages > Import people**. Drop in a ZIP, or any
number of Excel and CSV files. Relay recognises what each file holds, checks every row, and shows
what would happen. Nothing is saved until **Import now** is pressed.

To try it, use the made-up export linked on that page (`scripts/make_import_sample.py` writes it). It
has a few mistakes on purpose, so you can see how they are reported. Its applicants need the jobs from
`relay seed hiring`.

## What can be imported

| File | Must have | Can also have |
|---|---|---|
| Employees | code, name, joining date | email, phone, role, department, location, grade, manager, status, last working day, date of birth, PAN, Aadhaar, bank details, pay, leave |
| Leave balances | employee code | earned, casual and sick days |
| New hires | name, personal email, role, grade, manager, joining date, yearly pay | |
| Applicants | name, email, an open job, a resume (a file in the upload, or text) | whether they agreed |

Files can come in any order and under any name. Title lines above the header are skipped. If a
column or a file is not recognised, HR chooses what it is on the screen.

## What the import will not do

- **Skip a decision.** New hires go to the offer approver as usual, and onboarding cannot start before
  that. Applicants enter the normal hiring workflow, and need to have agreed to their resume being read.
- **Change someone already in Relay.** They are counted as already there and left alone, so a
  corrected file can be imported again. Opening leave is added only when Relay has none for them.
- **Give out access.** New managers get a manager's sign-in, because they have to approve things.
  Roles in a file are ignored, and existing sign-ins are never changed.
- **Guess.** A row that is missing something it needs is skipped, with the reason and row number. An
  optional value that looks wrong is left out, with a note.
- **Keep more than it needs.** Files are read in memory and not stored. Only the last four digits of an
  Aadhaar number are kept. For people who have left, identity, bank and pay details are not copied.
  The audit log records counts and a fingerprint of the files, not names.

## Limits

10 MB per file, 50 MB in total after unzipping, 500 files, 5,000 rows per sheet and 100 applicants at a
time. The old `.xls` format has to be saved as `.xlsx`. Employees' own documents are not imported yet.

## Supporting another HR system

Add its column names to [`definitions/imports/columns.yaml`](../definitions/imports/columns.yaml). No
code changes. The names there were written from common wording, not tested with a real export from each
product, so check the first import from a new system column by column.

## Where the code is

`relay/data_import/` reads files (`tables`), recognises columns (`columns`), checks values (`values`),
works out what to do (`plan`) and saves it (`save`). `relay/api/import_routes.py` has the two calls:
`POST /api/v1/imports/check` and `POST /api/v1/imports`. Importing needs the fingerprint the check
returned, so what is saved is what was looked at.
