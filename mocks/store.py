"""State for one mock system, including its idempotency behaviour.

With a `StateFile` every change is on disk before the system answers, as a real system's would be:
restarting it, or Relay, loses nothing. Without one the state lives in memory, for tests.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

Record = dict[str, Any]


class IdempotencyMode(StrEnum):
    """How a system protects against duplicates. Matches `OpSpec.idempotency_mode` (PRD 15.1).

    HEADER: honours `Idempotency-Key`, replaying the stored response.
    REFERENCE_LOOKUP: no protection; the client must look up `client_reference` before retrying.
    NATURAL_KEY: rejects a second resource for the same natural key with 409.
    """

    HEADER = "header"
    REFERENCE_LOOKUP = "reference_lookup"
    NATURAL_KEY = "natural_key"


@dataclass(frozen=True, slots=True)
class StoreResult:
    """Outcome of a write: an HTTP status, a JSON body and whether it replayed an earlier call."""

    status: int
    body: Record
    replayed: bool = False


def body_hash(payload: Record) -> str:
    """Return a stable hash of a JSON payload, used to catch a reused idempotency key."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


class StateFile:
    """Keeps every system's records and remembered calls in one SQLite file.

    It knows nothing of Relay: what is in here can disagree with what Relay thinks.
    """

    def __init__(self, path: Path) -> None:
        """Open the file, creating it the first time."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(
            "CREATE TABLE IF NOT EXISTS records"
            " (system TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY (system, id));"
            "CREATE TABLE IF NOT EXISTS calls (system TEXT, key TEXT, hash TEXT NOT NULL,"
            " status INTEGER NOT NULL, record_id TEXT NOT NULL, PRIMARY KEY (system, key));"
            "CREATE TABLE IF NOT EXISTS counters (system TEXT PRIMARY KEY, seq INTEGER NOT NULL);"
        )

    def load(self, system: str) -> tuple[dict[str, Record], dict[str, tuple[str, int, str]], int]:
        """A system's records, its remembered calls and its last number."""
        rows = self._db.execute(
            "SELECT id, body FROM records WHERE system = ? ORDER BY rowid", (system,)
        )
        records = {record_id: json.loads(body) for record_id, body in rows}
        calls = {
            key: (digest, status, record_id)
            for key, digest, status, record_id in self._db.execute(
                "SELECT key, hash, status, record_id FROM calls WHERE system = ?", (system,)
            )
        }
        seq = self._db.execute("SELECT seq FROM counters WHERE system = ?", (system,)).fetchone()
        return records, calls, seq[0] if seq else 0

    def save(
        self, system: str, record: Record, seq: int, call: tuple[str, str, int] | None
    ) -> None:
        """Write a changed record and the call that changed it, together."""
        with self._db:
            self._db.execute(
                "INSERT INTO records VALUES (?, ?, ?)"
                " ON CONFLICT (system, id) DO UPDATE SET body = excluded.body",
                (system, record["id"], json.dumps(record)),
            )
            self._db.execute(
                "INSERT INTO counters VALUES (?, ?)"
                " ON CONFLICT (system) DO UPDATE SET seq = excluded.seq",
                (system, seq),
            )
            if call is not None:
                key, digest, status = call
                self._db.execute(
                    "INSERT OR REPLACE INTO calls VALUES (?, ?, ?, ?, ?)",
                    (system, key, digest, status, record["id"]),
                )

    def delete(self, system: str, record_id: str) -> None:
        """Remove one record, keeping the calls that made it out of the way too."""
        with self._db:
            self._db.execute("DELETE FROM records WHERE system = ? AND id = ?", (system, record_id))
            self._db.execute(
                "DELETE FROM calls WHERE system = ? AND record_id = ?", (system, record_id)
            )

    def clear(self) -> None:
        """Forget every system."""
        with self._db:
            for table in ("records", "calls", "counters"):
                self._db.execute(f"DELETE FROM {table}")


@dataclass(slots=True)
class SystemStore:
    """Records of one system. Handlers never await inside a store call, so each call is atomic."""

    id_prefix: str
    mode: IdempotencyMode
    natural_key: str | None = None
    name: str = ""
    file: StateFile | None = None
    records: dict[str, Record] = field(default_factory=dict)
    _idempotent: dict[str, tuple[str, StoreResult]] = field(default_factory=dict)
    _seq: int = 0
    requests: int = 0
    side_effects: int = 0
    replays: int = 0

    def __post_init__(self) -> None:
        """Pick up where the last process stopped."""
        if self.file is not None:
            self.records, calls, self._seq = self.file.load(self.name)
            self._idempotent = {
                key: (digest, StoreResult(status, self.records[record_id]))
                for key, (digest, status, record_id) in calls.items()
                if record_id in self.records
            }

    def edit(self, record_id: str, changes: Record) -> Record | None:
        """Change a record behind Relay's back, as someone working in the system could."""
        record = self.records.get(record_id)
        if record is None:
            return None
        record.update({k: v for k, v in changes.items() if k != "id"})
        if self.file is not None:
            self.file.save(self.name, record, self._seq, None)
        return record

    def remove(self, record_id: str) -> bool:
        """Delete a record behind Relay's back."""
        if self.records.pop(record_id, None) is None:
            return False
        for key in [k for k, (_, r) in self._idempotent.items() if r.body["id"] == record_id]:
            del self._idempotent[key]
        if self.file is not None:
            self.file.delete(self.name, record_id)
        return True

    def create(
        self, payload: Record, *, idempotency_key: str | None, bypass_idempotency: bool = False
    ) -> StoreResult:
        """Create a record, honouring this system's idempotency mode unless told to bypass it."""
        check = None if bypass_idempotency else self._check_key(idempotency_key, payload)
        if check is not None:
            return check
        if self.natural_key is not None and not bypass_idempotency:
            value = payload[self.natural_key]
            for existing in self.records.values():
                if existing[self.natural_key] == value:
                    body = {"error": "already_exists", "existing_id": existing["id"]}
                    return StoreResult(409, body)
        self._seq += 1
        record: Record = {
            **payload,
            "id": f"{self.id_prefix}-{self._seq:05d}",
            "status": "active",
            "created_at": datetime.now(UTC).isoformat(),
        }
        self.records[record["id"]] = record
        self.side_effects += 1
        return self._remember(idempotency_key, payload, StoreResult(201, record))

    def act(
        self,
        record_id: str,
        *,
        status: str | None,
        append: tuple[str, str] | None,
        payload: Record,
        idempotency_key: str | None,
        bypass_idempotency: bool = False,
    ) -> StoreResult:
        """Apply a state change or append to a list field of an existing record."""
        record = self.records.get(record_id)
        if record is None:
            return StoreResult(404, {"error": "not_found"})
        check = None if bypass_idempotency else self._check_key(idempotency_key, payload)
        if check is not None:
            return check
        if status is not None and record["status"] != status:
            record["status"] = status
            self.side_effects += 1
        if append is not None:
            name, value = append
            record.setdefault(name, []).append(value)
            self.side_effects += 1
        return self._remember(idempotency_key, payload, StoreResult(200, record))

    def lookup(self, filters: dict[str, str]) -> list[Record]:
        """Return the records whose fields equal every filter value."""
        return [
            r for r in self.records.values() if all(str(r.get(k)) == v for k, v in filters.items())
        ]

    def reset(self) -> None:
        """Forget everything, including counters."""
        self.records.clear()
        self._idempotent.clear()
        self._seq = self.requests = self.side_effects = self.replays = 0

    def _check_key(self, key: str | None, payload: Record) -> StoreResult | None:
        if self.mode is not IdempotencyMode.HEADER or key is None:
            return None
        seen = self._idempotent.get(key)
        if seen is None:
            return None
        stored_hash, result = seen
        if stored_hash != body_hash(payload):
            return StoreResult(422, {"error": "idempotency_key_reused"})
        self.replays += 1
        return StoreResult(result.status, result.body, replayed=True)

    def _remember(self, key: str | None, payload: Record, result: StoreResult) -> StoreResult:
        if self.mode is IdempotencyMode.HEADER and key is not None:
            self._idempotent[key] = (body_hash(payload), result)
        if self.file is not None:
            remembered = self.mode is IdempotencyMode.HEADER and key is not None
            call = (key, body_hash(payload), result.status) if remembered and key else None
            self.file.save(self.name, result.body, self._seq, call)
        return result
