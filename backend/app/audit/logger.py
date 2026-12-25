import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from typing import Any
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError


GENESIS_HASH = "0" * 64
_AUDIT_LOCKS_MUTEX = threading.Lock()
_AUDIT_LOCKS: dict[tuple[int, str], threading.RLock] = {}


def _get_audit_lock(db: Database) -> threading.RLock:
    key = (id(db.client), db.name)
    with _AUDIT_LOCKS_MUTEX:
        lock = _AUDIT_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _AUDIT_LOCKS[key] = lock
        return lock


def _compute_entry_hash(
    sequence: int,
    timestamp_iso: str,
    actor_id: str,
    event_type: str,
    record_ref: str,
    details: dict[str, Any],
    prev_hash: str,
) -> str:
    payload = {
        "sequence": sequence,
        "timestamp": timestamp_iso,
        "actor_id": actor_id,
        "event_type": event_type,
        "record_ref": record_ref,
        "details": details,
        "prev_hash": prev_hash,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record_audit_event(
    db: Database,
    *,
    actor_id: str,
    actor_email: str,
    event_type: str,
    record_ref: str,
    details: dict[str, Any] | None = None,
    is_synthetic: bool = False,
) -> dict[str, Any]:
    col = db["audit_logs"]
    clean_details = details or {}
    lock = _get_audit_lock(db)
    with lock:
        last_exc: Exception | None = None
        for attempt in range(1, 26):
            last_entry = col.find_one(sort=[("sequence", DESCENDING)])
            next_seq = (last_entry["sequence"] + 1) if last_entry else 1
            prev_hash = last_entry["entry_hash"] if last_entry else GENESIS_HASH
            ts = datetime.now(timezone.utc)
            ts_iso = ts.isoformat()
            entry_hash = _compute_entry_hash(
                sequence=next_seq,
                timestamp_iso=ts_iso,
                actor_id=actor_id,
                event_type=event_type,
                record_ref=record_ref,
                details=clean_details,
                prev_hash=prev_hash,
            )
            doc = {
                "sequence": next_seq,
                "timestamp": ts,
                "timestamp_iso": ts_iso,
                "actor_id": actor_id,
                "actor_email": actor_email,
                "event_type": event_type,
                "record_ref": record_ref,
                "details": clean_details,
                "prev_hash": prev_hash,
                "entry_hash": entry_hash,
                "digest_short": f"sha256:{entry_hash[:6]}...{entry_hash[-4:]}",
                "is_synthetic": is_synthetic,
            }
            try:
                col.insert_one(doc)
                return doc
            except DuplicateKeyError as exc:
                last_exc = exc
                time.sleep(min(0.002 * attempt, 0.04))
        raise last_exc or RuntimeError("Failed to allocate unique audit log sequence number.")


def verify_audit_chain(db: Database) -> dict[str, Any]:
    entries = list(db["audit_logs"].find().sort("sequence", 1))
    if not entries:
        return {"verified": True, "total_entries": 0, "broken_sequence": None}

    expected_prev = GENESIS_HASH
    for entry in entries:
        if entry.get("prev_hash") != expected_prev:
            return {
                "verified": False,
                "total_entries": len(entries),
                "broken_sequence": entry.get("sequence"),
                "reason": "prev_hash mismatch",
            }
        recomputed = _compute_entry_hash(
            sequence=entry["sequence"],
            timestamp_iso=entry["timestamp_iso"],
            actor_id=entry["actor_id"],
            event_type=entry["event_type"],
            record_ref=entry["record_ref"],
            details=entry.get("details", {}),
            prev_hash=entry["prev_hash"],
        )
        if recomputed != entry.get("entry_hash"):
            return {
                "verified": False,
                "total_entries": len(entries),
                "broken_sequence": entry.get("sequence"),
                "reason": "entry_hash mismatch (tampering detected)",
            }
        expected_prev = entry["entry_hash"]

    return {"verified": True, "total_entries": len(entries), "broken_sequence": None}
