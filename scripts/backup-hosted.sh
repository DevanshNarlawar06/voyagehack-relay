#!/usr/bin/env bash
# Back up a hosted database and the uploaded documents, without Docker.
# Usage: scripts/backup-hosted.sh [directory]     (default: backups/)
# Needs pg_dump at least as new as the server. Keeps the newest 14 of each.
# RELAY_ENCRYPTION_KEY is not included: store it separately.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
DIR="${1:-backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PYTHON="${PYTHON:-.venv/bin/python}"
mkdir -p "$DIR"

# The connection goes through PG* variables, so the password never shows in the process list.
SETTINGS="$("$PYTHON" - <<'PY'
import os
import shlex
from urllib.parse import parse_qs, unquote, urlsplit

from dotenv import dotenv_values

env = {**dotenv_values(".env"), **os.environ}
url = urlsplit(env["DATABASE_URL"])
values = {
    "PGHOST": url.hostname,
    "PGPORT": str(url.port or 5432),
    "PGUSER": unquote(url.username or ""),
    "PGPASSWORD": unquote(url.password or ""),
    "PGDATABASE": url.path.lstrip("/"),
    "PGSSLMODE": parse_qs(url.query).get("sslmode", ["prefer"])[0],
    "DOCUMENTS": env.get("RELAY_STORAGE_DIR") or "storage/documents",
}
for name, value in values.items():
    print(f"export {name}={shlex.quote(value or '')}")
PY
)"
eval "$SETTINGS"

# Write to .part first, so a failed run never leaves something that looks like a good backup.
trap 'rm -f "$DIR"/*.part' EXIT
mkdir -p "$DOCUMENTS"
# Only Relay's schema: the others belong to the hosting provider.
pg_dump -n public -Fc > "$DIR/db-$STAMP.dump.part"
tar -C "$DOCUMENTS" -czf "$DIR/documents-$STAMP.tar.gz.part" .
mv "$DIR/db-$STAMP.dump.part" "$DIR/db-$STAMP.dump"
mv "$DIR/documents-$STAMP.tar.gz.part" "$DIR/documents-$STAMP.tar.gz"

for prefix in db documents; do
  find "$DIR" -maxdepth 1 -name "$prefix-*" ! -name '*.part' | sort -r | tail -n +15 | xargs -r rm -f --
done
echo "saved $DIR/db-$STAMP.dump and $DIR/documents-$STAMP.tar.gz"
