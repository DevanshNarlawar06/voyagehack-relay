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
   database calls, so distance is felt: with the backend in India and the database in Ireland, a page
   takes 2 to 4 seconds. Save the database password.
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

## Host it free on Render

For a demo with synthetic data. `render.yaml` describes one free web service in Frankfurt that runs
the API with one worker in the same process, plus the mocks. No server, domain or Docker is needed;
Render provides the `https` address.

**What the free plan means**

- It [sleeps after 15 minutes without a visitor](https://render.com/docs/free), and that can't be
  changed. Asleep, workflows and reminders wait. Step 3 keeps it awake during set hours.
- It is slow. Limited to 512 MB and a tenth of a CPU on a test machine, it answered
  1.5 to 2.5 minutes after starting and began background work after 3 to 7. Memory peaked at 409 MB.
- It has no lasting disk. The original files people upload are lost at each restart. What Relay read
  from them, and everything else, is in the database. The mocks start empty each time.

**1. Create the service**

1. In Render, choose **New > Blueprint** and connect this repository.
2. Fill in the values it asks for:
   - `DATABASE_URL` and `RELAY_ENCRYPTION_KEY`: the same as in the `.env` the database was loaded with.
   - `RELAY_ACCESS_CODE`: a long code that people type to sign in, for example from `openssl rand -hex 8`.
   - `GEMINI_API_KEY`. To use the offline mock model instead, set both `RELAY_MODEL_TIER1` and
     `RELAY_MODEL_TIER2` to `mock`.
   - For Slack and Discord: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `DISCORD_BOT_TOKEN` and
     `DISCORD_INVITE_URL`. Stop every other copy of Relay that uses the same bots, on your own
     computer too, or messages will go to the wrong copy. They answer only while the service is awake.
3. Create it and open `https://YOUR-SERVICE.onrender.com/api/v1/health`. It should show `{"status":"ok"}`.
4. Sign in and raise a data request. If it stays on "waiting", the encryption key is probably wrong:
   the service starts with any valid key, but can't read data that was stored with another one.

Starting applies new migrations and updates the demo users. It never loads or resets the demo data.
While it is live, don't run `relay up` or another copy against the same database.

**2. Connect the console:** in Vercel, set `NEXT_PUBLIC_RELAY_API_URL` to the service's address and
redeploy, as in [deployment.md](deployment.md#3-connect-the-console).

**3. Keep it awake from 8:00 AM to 1:00 PM**

Create a free job at [cron-job.org](https://cron-job.org) for the health address above, with the time
zone **Asia/Kolkata** and the custom schedule:

```
*/10 8-12 * * *
```

The last visit is at 12:50 PM, so the service sleeps at about 1:05 PM. The 8:00 visit wakes it, and it
is fully ready by about 8:10; to be ready at 8:00, add a second job with `50 7 * * *`. The first visit
may be reported as timed out, because the service is still starting. That is expected.

**To update,** choose **Manual Deploy** in Render. Merging to `main` does not deploy, because each start
changes the shared database. Back up first.

## Host it publicly

For an Ubuntu server with 2 GB of RAM or more, in the **same region as the database**, and a domain
name whose A record points at it. Allow inbound ports 22, 80 and 443 only.

**1. Install Relay** in `/opt/relay`, owned by its own user:

```bash
sudo useradd --system --home-dir /opt/relay relay
sudo install -d -o relay -g relay /opt/relay
sudo -u relay git clone https://github.com/DevanshNarlawar06/voyagehack-relay.git /opt/relay
```

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) for all users, for example in
`/usr/local/bin`. Then, with Python kept where the service can read it:

```bash
cd /opt/relay
sudo -u relay env UV_PYTHON_INSTALL_DIR=/opt/relay/.python uv sync --frozen --no-dev --extra llm
sudo -u relay mkdir -p storage/documents
sudo -u relay cp .env.example .env && sudo chmod 600 .env
sudo -u relay nano .env
```

Set the values from step 2, and also:

- `RELAY_JWT_SECRET`: `openssl rand -hex 32`
- `RELAY_ACCESS_CODE`: the code people type to sign in. **Without it anyone can sign in.**
- `RELAY_CONSOLE_ORIGIN` and `RELAY_WEB_URL`: the console's exact address, with `https://`

**2. Start it at boot.**

```bash
sudo cp deploy/relay.service /etc/systemd/system/
sudo systemctl enable --now relay
journalctl -u relay -f
```

**3. Add HTTPS** with [Caddy](https://caddyserver.com/docs/install#debian-ubuntu-raspbian), which gets
and renews the certificate:

```bash
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo systemctl edit caddy
```

Enter this with your own domain, save, then run `sudo systemctl restart caddy`:

```
[Service]
Environment=RELAY_API_DOMAIN=api.example.com
Environment=RELAY_API_UPSTREAM=127.0.0.1:8000
```

Check `https://api.example.com/api/v1/health`, then connect the console as in
[deployment.md](deployment.md#3-connect-the-console).

**To update:** back up, then

```bash
cd /opt/relay && sudo -u relay git pull
sudo -u relay env UV_PYTHON_INSTALL_DIR=/opt/relay/.python uv sync --frozen --no-dev --extra llm
sudo systemctl restart relay
```

## Back up and restore

`bash scripts/backup-hosted.sh` saves the database and uploaded documents to `backups/` and keeps the
newest 14 of each. It needs `pg_dump` at least as new as the server (17 for a new Supabase project).
Keep a copy off the machine, and store `RELAY_ENCRYPTION_KEY` separately: a backup is useless without it.

To restore into a **new, empty** project, point `.env` at it with the original encryption key, run
`uv run relay db upgrade`, then, with that project's connection details:

```bash
pg_restore --clean --if-exists --no-owner -n public --exit-on-error -h HOST -U USER -d postgres backups/db-STAMP.dump
tar -C storage/documents -xzf backups/documents-STAMP.tar.gz
uv run relay audit verify
```

`--clean` replaces Relay's tables in the database you name, so check the host first.
