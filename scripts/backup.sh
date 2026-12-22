#!/usr/bin/env bash
# Back up the production database and uploaded documents. Run it on the server.
# Usage: scripts/backup.sh [directory]     (default: backups/)
# Keeps the newest 14 of each. RELAY_ENCRYPTION_KEY is not included: store it separately.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
DIR="${1:-backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
COMPOSE=(docker compose -f docker-compose.prod.yml)
mkdir -p "$DIR"

# Write to .part first, so a failed run never leaves something that looks like a good backup.
trap 'rm -f "$DIR"/*.part' EXIT
"${COMPOSE[@]}" exec -T postgres pg_dump -U relay -Fc relay > "$DIR/db-$STAMP.dump.part"
"${COMPOSE[@]}" exec -T api sh -c 'tar -C /app/storage -czf - .' > "$DIR/documents-$STAMP.tar.gz.part"
mv "$DIR/db-$STAMP.dump.part" "$DIR/db-$STAMP.dump"
mv "$DIR/documents-$STAMP.tar.gz.part" "$DIR/documents-$STAMP.tar.gz"

for prefix in db documents; do
  find "$DIR" -maxdepth 1 -name "$prefix-*" ! -name '*.part' | sort -r | tail -n +15 | xargs -r rm -f --
done
echo "saved $DIR/db-$STAMP.dump and $DIR/documents-$STAMP.tar.gz"
