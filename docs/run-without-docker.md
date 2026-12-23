# Run Relay without Docker

`relay up` runs the mock TBO systems, the API and two workers as ordinary processes. The database is
a hosted Postgres (Supabase below) or one you installed. The Docker setup in the
[README](../README.md) still works; use one or the other, because both want ports 8000 and 9000.

Use synthetic data only.

## You need

- Python 3.12, [uv](https://docs.astral.sh/uv/) and Node 20+. If `uv` is not found on Windows but was
  installed with pip, write `python -m uv` instead.
- Postgres 16 or newer with the `pgvector` extension available. The first migration turns it on.

## 1. Create the database (Supabase)

1. Create a project in the region nearest to where the backend will run. Every step makes several
   database calls, so distance is felt. Save the database password.
2. In the project's API settings, **turn the Data API off**. Relay does not use it, and Relay's tables
   have no row-level security, so leaving it on could let people read them past Relay's own checks.
3. Click **Connect** and copy the **Session pooler** string (port 5432). Don't use the Transaction
   pooler (port 6543), which can clash with prepared statements. The direct connection usually
   needs IPv6.

For a Postgres you installed yourself, create an empty database and use its address.

## 2. Configure

```bash
cp .env.example .env
uv sync --extra llm
uv run relay config gen-key       # paste into .env as RELAY_ENCRYPTION_KEY
```

Then set these in `.env`:

```
DATABASE_URL=postgresql+psycopg://postgres.PROJECT_REF:PASSWORD@HOST:5432/postgres?sslmode=require
RELAY_DB_POOL_SIZE=2
RELAY_DB_MAX_OVERFLOW=2
```

- The address must start with `postgresql+psycopg://`, not `postgresql://`.
- URL-encode special characters in the password (`@` becomes `%40`).
- Keep the same `RELAY_ENCRYPTION_KEY` for the life of the database. Data stored with one key can't be
  read with another.

**Connection limit.** Each process holds at most pool size + overflow connections. With the values
above, the API and two workers use up to 12. Without them it is 45, more than a small hosted plan may
allow. Check your plan's limit. Commands such as `relay simulate` add one more process while they run.

## 3. Start

```bash
uv run relay up
```

This applies migrations, creates the demo users, then starts everything. A process that crashes is
restarted; one that fails straight after starting stops the stack and shows why. Ctrl+C stops it all.

| Option | Default | Use |
|---|---|---|
| `--api-port`, `--mocks-port` | 8000, 9000 | When a port is taken |
| `--workers` | 2 | Number of engine workers |
| `--host` | 127.0.0.1 | Address the API listens on |
| `--slack` | off | Also run the [Slack app](slack.md) |

The mocks always listen on this machine only.

## 4. Load the demo data

In a second terminal, while `relay up` runs:

```bash
uv run relay seed load
uv run relay seed hiring
```

To also play the scenarios on a fast clock, the workers must not be running, or they compete for the
same steps. Stop `relay up`, start only the mocks, and run the simulation:

```bash
uv run uvicorn mocks.app:create_app --factory --port 9000      # first terminal
uv run relay simulate --workflow all                           # second terminal
```

Stop the mocks afterwards and start `relay up` again.

Check it:

```bash
curl http://localhost:8000/api/v1/health
uv run relay audit verify
```

Then start the console as in the README's quick start.

## Good to know

- Uploaded documents are saved on this machine's disk (`RELAY_STORAGE_DIR`), not in Supabase. The API
  and workers must share that folder.
- The mocks keep their records in memory, so a restart empties them.
- Free hosted databases can pause when unused. Open the project before a demo.
- The tests create and drop whole databases. Run them against a local Postgres or in CI, not Supabase.
- This guide covers one machine you control. Public hosting without Docker also needs HTTPS and
  something to start `relay up` at boot; [deployment.md](deployment.md) covers public hosting with
  Docker.
