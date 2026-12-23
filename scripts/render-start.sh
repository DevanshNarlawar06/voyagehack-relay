#!/usr/bin/env bash
# Start command for the free Render service (render.yaml). It has 512 MB, so this runs two
# processes instead of the five of `relay up`: the mocks, and the API with its worker.
set -euo pipefail
cd "$(dirname "$0")/.."
# Without these Relay would still start, but with a public encryption key or open sign-in.
for name in DATABASE_URL RELAY_ENCRYPTION_KEY RELAY_JWT_SECRET RELAY_ACCESS_CODE; do
  if [[ -z "${!name:-}" ]]; then
    echo "$name is not set. Add it under Environment in Render." >&2
    exit 1
  fi
done
export RELAY_MOCKS_URL=http://127.0.0.1:9000 RELAY_NOTIFY_URL=http://127.0.0.1:9000

# One process for both, because starting Python is slow here. Both are safe to repeat.
.venv/bin/python -c "from relay.cli import db_upgrade, seed_users; db_upgrade('head'); seed_users(None)"

trap 'kill $(jobs -p) 2>/dev/null || true; wait' EXIT
trap 'exit 0' TERM INT
.venv/bin/python -m uvicorn mocks.app:create_app --factory --host 127.0.0.1 --port 9000 --log-level warning &
.venv/bin/python -m uvicorn relay.bootstrap:create_app_with_worker --factory --host 0.0.0.0 --port "${PORT:-10000}" &
# If either stops, stop both: Render then restarts the service.
wait -n || true
echo "a process stopped; ending so that Render restarts the service" >&2
exit 1
