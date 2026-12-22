# Deploy the full system

The console runs on Vercel. Everything else runs on one Linux server with Docker Compose:

```
Vercel (console) --HTTPS--> Caddy --> api
                                      worker x2, mocks, postgres, slack (optional)
```

Only Caddy publishes ports. The files are `docker-compose.prod.yml`, `deploy/Caddyfile` and
`.env.production.example`. This is a public **demo**: synthetic data only, and `demo_mode` stays on.

## You need

- An Ubuntu server with 4 GB of RAM and Docker Engine with the Compose plugin
  ([install guide](https://docs.docker.com/engine/install/ubuntu/)). Allow inbound ports 22, 80
  and 443 only, in the provider's firewall.
- A domain name, for example `api.example.com`, with a DNS A record that points at the server.
  Caddy needs this to get the HTTPS certificate.

## 1. Configure

On the server:

```bash
git clone https://github.com/DevanshNarlawar06/voyagehack-relay.git relay && cd relay
cp .env.production.example .env && chmod 600 .env
nano .env
```

Fill in every required value. The comments in the file give the command that generates each secret.
Compose refuses to start if one is blank. Set `RELAY_ENCRYPTION_KEY` before the first start and keep
a copy in a password manager: data stored with one key can't be read with another.

`.env` also sets `COMPOSE_FILE`, so plain `docker compose` commands use the production file.

## 2. Start and load the data

```bash
docker compose up -d --build --wait
docker compose stop worker
docker compose exec api uv run --no-sync relay seed load
docker compose exec api uv run --no-sync relay simulate --workflow all
docker compose start worker
```

The API applies migrations and creates the demo users when it starts. The simulation plays the demo
scenarios on a fast clock, so the workers are stopped while it runs. Run it once, on a fresh database.

Check it:

```bash
curl https://api.example.com/api/v1/health       # {"status":"ok"}
docker compose exec api uv run --no-sync relay audit verify
docker compose ps
```

## 3. Connect the console

1. In the Vercel project, set `NEXT_PUBLIC_RELAY_API_URL=https://api.example.com` for Production.
2. Redeploy. The value is built into the page, so changing it does nothing until you do.
3. Check that `RELAY_CONSOLE_ORIGIN` in the server's `.env` is exactly the console's address. The API
   accepts one origin, so Vercel preview addresses can't call it.

Sign in with the access code and any demo account. To go back to the built-in sample data, remove the
variable and redeploy. For demo day, keep a second Vercel project without the variable as a fallback.

## 4. Optional: Gemini and Slack

- **Gemini:** set `GEMINI_API_KEY`, `RELAY_MODEL_TIER1` and `RELAY_MODEL_TIER2`. The API limits each
  account to 30 chat messages a minute, but has no total spending limit, so set a quota or budget with
  Google too.
- **Slack:** follow [slack.md](slack.md), then set both tokens and `COMPOSE_PROFILES=slack`.

Apply changes to `.env` with `docker compose up -d`.

## Everyday operations

| Task | Command |
|---|---|
| Logs | `docker compose logs -f api worker` |
| Deploy an update | `bash scripts/backup.sh && git pull && docker compose up -d --build --wait` |
| Change the access code | edit `.env`, then `docker compose up -d` |
| Sign everyone out | change `RELAY_JWT_SECRET`, then `docker compose up -d` (also ends document upload links) |

Changing the access code doesn't end sessions that are already open.

The containers restart after a crash or a reboot. The mock systems keep their records in memory, so a
restart of `mocks` empties them; Relay's own history stays in Postgres.

## Back up and restore

`bash scripts/backup.sh` saves the database and the uploaded documents to `backups/` and keeps the
newest 14 of each. To run it every night:

```bash
(crontab -l 2>/dev/null; echo "0 2 * * * cd $PWD && bash scripts/backup.sh >> backups/backup.log 2>&1") | crontab -
```

Copy the backups off the server as well. They are useless without `RELAY_ENCRYPTION_KEY`, which is
not in them.

Restoring **replaces** the current database. Check first that both backup files exist and are not empty,
then put their timestamp in place of `STAMP`:

```bash
docker compose stop api worker slack
docker compose exec -T postgres dropdb -U relay --force relay
docker compose exec -T postgres createdb -U relay relay
docker compose exec -T postgres pg_restore -U relay -d relay --exit-on-error < backups/db-STAMP.dump
docker compose up -d --wait
docker compose exec -T api sh -c 'tar -C /app/storage -xzf -' < backups/documents-STAMP.tar.gz
docker compose exec api uv run --no-sync relay audit verify
```

## Known limits

- One server: if it is down, the live demo is down.
- Sign-in is a shared code plus a choice of demo account, not real accounts. Don't load real data.
- The sign-in rate limit is kept in memory, so run only one `api` container.
