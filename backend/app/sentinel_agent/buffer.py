"""Tamper-evident local SQLite offline event buffer and key protection for Ghost Sentinel agent."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from app.config import _restrict_file_permissions
from app.services.sentinel_chain import (
    CANONICAL_EVENT_TYPES,
    GENESIS_EVENT_HASH,
    assert_no_sensitive_material,
    compute_event_evidence_hash,
    generate_device_ed25519_keypair,
    public_key_fingerprint,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class LocalSentinelBuffer:
    """
    Append-only SQLite event store maintaining an unbroken SHA-256 hash chain across
    online submission and offline disconnected buffering.
    """

    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        _restrict_file_permissions(self.state_dir)
        self.db_path = self.state_dir / "sentinel_buffer.db"
        self.key_path = self.state_dir / "device_ed25519.pem"
        self.config_path = self.state_dir / "agent_config.json"
        self.marker_path = self.state_dir / "runtime_state.json"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS local_events (
                    sequence_number INTEGER PRIMARY KEY,
                    event_id TEXT UNIQUE NOT NULL,
                    centre_id INTEGER NOT NULL,
                    device_uid TEXT NOT NULL,
                    paper_id INTEGER,
                    paper_version INTEGER,
                    event_type TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    actor_identity TEXT NOT NULL,
                    process_identity TEXT NOT NULL,
                    file_path_redacted TEXT,
                    description TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    previous_event_hash TEXT NOT NULL,
                    evidence_hash TEXT NOT NULL,
                    synchronization_status TEXT NOT NULL DEFAULT 'buffered',
                    sync_error TEXT,
                    synced_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_meta (
                    meta_key TEXT PRIMARY KEY,
                    meta_value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS capsule_unlock_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    highest_epoch INTEGER NOT NULL DEFAULT 0,
                    last_trusted_time_ts INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO capsule_unlock_state(id, highest_epoch, last_trusted_time_ts, updated_at)
                VALUES(1, 0, 0, ?)
                """,
                (utc_now().isoformat(timespec="microseconds"),),
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS consumed_capsules (
                    capsule_sha256 TEXT PRIMARY KEY,
                    epoch INTEGER NOT NULL,
                    consumed_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        _restrict_file_permissions(self.db_path)

    def ensure_device_keypair(self) -> tuple[str, str, str]:
        """Load or generate device Ed25519 keypair with 0600 / current-owner-only permissions."""
        if self.key_path.exists():
            priv_pem = self.key_path.read_text(encoding="utf-8")
            from cryptography.hazmat.primitives import serialization

            priv_obj = serialization.load_pem_private_key(priv_pem.encode("utf-8"), password=None)
            pub_pem = priv_obj.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            ).decode("utf-8")
            return priv_pem, pub_pem, public_key_fingerprint(pub_pem)

        priv_pem, pub_pem, fp = generate_device_ed25519_keypair()
        self.key_path.write_text(priv_pem, encoding="utf-8")
        _restrict_file_permissions(self.key_path)
        return priv_pem, pub_pem, fp

    def save_config(self, config: dict[str, Any]) -> None:
        self.config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        _restrict_file_permissions(self.config_path)

    def load_config(self) -> dict[str, Any] | None:
        if not self.config_path.exists():
            return None
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO agent_meta(meta_key, meta_value) VALUES(?, ?) "
                "ON CONFLICT(meta_key) DO UPDATE SET meta_value=excluded.meta_value",
                (key, value),
            )
            conn.commit()

    def get_meta(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT meta_value FROM agent_meta WHERE meta_key=?", (key,)).fetchone()
            return str(row["meta_value"]) if row is not None else None

    def last_chain_tip(self) -> tuple[int, str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT sequence_number, evidence_hash FROM local_events ORDER BY sequence_number DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return 0, GENESIS_EVENT_HASH
            return int(row["sequence_number"]), str(row["evidence_hash"])

    def append_event(
        self,
        *,
        centre_id: int,
        device_uid: str,
        event_type: str,
        severity: str,
        actor_identity: str,
        process_identity: str,
        description: str,
        file_path_redacted: str | None = None,
        paper_id: int | None = None,
        paper_version: int | None = None,
        metadata: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        if event_type not in CANONICAL_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type: {event_type}")
        safe_meta = dict(metadata or {})
        assert_no_sensitive_material(safe_meta, field_path="metadata")
        assert_no_sensitive_material(description, field_path="description")

        ev_id = event_id or str(uuid.uuid4())
        ev_ts = (timestamp or utc_now()).astimezone(timezone.utc)
        ts_iso = ev_ts.isoformat(timespec="microseconds")

        with self._connect() as conn:
            last_row = conn.execute(
                "SELECT sequence_number, evidence_hash FROM local_events ORDER BY sequence_number DESC LIMIT 1"
            ).fetchone()
            seq_no = (int(last_row["sequence_number"]) + 1) if last_row else 1
            prev_hash = str(last_row["evidence_hash"]) if last_row else GENESIS_EVENT_HASH

            ev_hash = compute_event_evidence_hash(
                event_id=ev_id,
                centre_id=centre_id,
                device_uid=device_uid,
                paper_id=paper_id,
                paper_version=paper_version,
                sequence_number=seq_no,
                event_type=event_type,
                timestamp=ts_iso,
                severity=severity,
                actor_identity=actor_identity,
                process_identity=process_identity,
                file_path_redacted=file_path_redacted,
                description=description,
                metadata_json=safe_meta,
                previous_event_hash=prev_hash,
            )

            conn.execute(
                """
                INSERT INTO local_events(
                    sequence_number, event_id, centre_id, device_uid, paper_id, paper_version,
                    event_type, timestamp, severity, actor_identity, process_identity,
                    file_path_redacted, description, metadata_json, previous_event_hash,
                    evidence_hash, synchronization_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'buffered')
                """,
                (
                    seq_no,
                    ev_id,
                    int(centre_id),
                    device_uid,
                    paper_id,
                    paper_version,
                    event_type,
                    ts_iso,
                    severity,
                    actor_identity,
                    process_identity,
                    file_path_redacted,
                    description,
                    json.dumps(safe_meta, sort_keys=True),
                    prev_hash,
                    ev_hash,
                ),
            )
            conn.commit()

        return {
            "event_id": ev_id,
            "centre_id": int(centre_id),
            "device_uid": device_uid,
            "paper_id": paper_id,
            "paper_version": paper_version,
            "sequence_number": seq_no,
            "event_type": event_type,
            "timestamp": ts_iso,
            "severity": severity,
            "actor_identity": actor_identity,
            "process_identity": process_identity,
            "file_path_redacted": file_path_redacted,
            "description": description,
            "metadata": safe_meta,
            "previous_event_hash": prev_hash,
            "evidence_hash": ev_hash,
            "synchronization_status": "buffered",
        }

    def pending_events(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM local_events
                WHERE synchronization_status IN ('buffered', 'retry')
                ORDER BY sequence_number ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "event_id": r["event_id"],
                    "centre_id": r["centre_id"],
                    "paper_id": r["paper_id"],
                    "paper_version": r["paper_version"],
                    "sequence_number": r["sequence_number"],
                    "event_type": r["event_type"],
                    "timestamp": r["timestamp"],
                    "severity": r["severity"],
                    "actor_identity": r["actor_identity"],
                    "process_identity": r["process_identity"],
                    "file_path_redacted": r["file_path_redacted"],
                    "description": r["description"],
                    "metadata": json.loads(r["metadata_json"]),
                    "previous_event_hash": r["previous_event_hash"],
                    "evidence_hash": r["evidence_hash"],
                }
            )
        return out

    def pending_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM local_events WHERE synchronization_status IN ('buffered', 'retry')"
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def mark_sync_outcomes(self, outcomes: list[dict[str, Any]]) -> None:
        now_iso = utc_now().isoformat()
        with self._connect() as conn:
            for item in outcomes:
                ev_id = item.get("event_id")
                st = item.get("status")
                if not ev_id:
                    continue
                if st in ("accepted", "duplicate"):
                    conn.execute(
                        "UPDATE local_events SET synchronization_status='synced', synced_at=?, sync_error=NULL WHERE event_id=?",
                        (now_iso, ev_id),
                    )
                elif st == "rejected":
                    conn.execute(
                        "UPDATE local_events SET synchronization_status='rejected', sync_error=? WHERE event_id=?",
                        (str(item.get("reason", "Rejected by server")), ev_id),
                    )
            conn.commit()
        self.set_meta("last_synced_at", now_iso)

    def verify_local_chain(self) -> tuple[bool, str | None]:
        """Verify continuity and SHA-256 hashes of every locally stored event."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM local_events ORDER BY sequence_number ASC"
            ).fetchall()

        expected_prev = GENESIS_EVENT_HASH
        expected_seq = 1
        for r in rows:
            if int(r["sequence_number"]) != expected_seq:
                return False, f"Sequence gap detected at local buffer row {r['sequence_number']} (expected {expected_seq})."
            if str(r["previous_event_hash"]) != expected_prev:
                return False, f"Previous hash mismatch at local sequence {expected_seq}."
            recomputed = compute_event_evidence_hash(
                event_id=str(r["event_id"]),
                centre_id=int(r["centre_id"]),
                device_uid=str(r["device_uid"]),
                paper_id=r["paper_id"],
                paper_version=r["paper_version"],
                sequence_number=int(r["sequence_number"]),
                event_type=str(r["event_type"]),
                timestamp=str(r["timestamp"]),
                severity=str(r["severity"]),
                actor_identity=str(r["actor_identity"]),
                process_identity=str(r["process_identity"]),
                file_path_redacted=r["file_path_redacted"],
                description=str(r["description"]),
                metadata_json=json.loads(r["metadata_json"]),
                previous_event_hash=str(r["previous_event_hash"]),
            )
            if recomputed != str(r["evidence_hash"]):
                return False, f"Local event {r['event_id']} failed SHA-256 integrity check (possible SQLite tampering)."
            expected_prev = str(r["evidence_hash"])
            expected_seq += 1

        return True, None

    def get_capsule_state(self) -> dict[str, int]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT highest_epoch, last_trusted_time_ts FROM capsule_unlock_state WHERE id=1"
            ).fetchone()
            if row is None:
                return {"highest_epoch": 0, "last_trusted_time_ts": 0}
            return {
                "highest_epoch": int(row["highest_epoch"]),
                "last_trusted_time_ts": int(row["last_trusted_time_ts"]),
            }

    def is_capsule_consumed(self, capsule_sha256: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM consumed_capsules WHERE capsule_sha256=?",
                (capsule_sha256,),
            ).fetchone()
            return row is not None

    def is_cosign_consumed(self, cosign_sha256: str) -> bool:
        return self.is_capsule_consumed(f"COSIGN:{cosign_sha256}")

    def record_cosign_consumed(self, cosign_sha256: str, epoch: int = 0) -> None:
        now_iso = utc_now().isoformat(timespec="microseconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO consumed_capsules(capsule_sha256, epoch, consumed_at) VALUES(?, ?, ?)",
                (f"COSIGN:{cosign_sha256}", int(epoch), now_iso),
            )
            conn.commit()

    def record_capsule_unlock(self, *, capsule_sha256: str, epoch: int, trusted_ts: int) -> None:
        now_iso = utc_now().isoformat(timespec="microseconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO consumed_capsules(capsule_sha256, epoch, consumed_at) VALUES(?, ?, ?)",
                (capsule_sha256, int(epoch), now_iso),
            )
            conn.execute(
                """
                UPDATE capsule_unlock_state
                SET highest_epoch = MAX(highest_epoch, ?),
                    last_trusted_time_ts = MAX(last_trusted_time_ts, ?),
                    updated_at = ?
                WHERE id = 1
                """,
                (int(epoch), int(trusted_ts), now_iso),
            )
            conn.commit()

    def record_event(
        self,
        *,
        centre_id: int,
        device_uid: str,
        event_type: str,
        severity: str,
        actor_identity: str,
        process_identity: str,
        description: str,
        file_path_redacted: str | None = None,
        paper_id: int | None = None,
        paper_version: int | None = None,
        metadata: dict[str, Any] | None = None,
        metadata_json: dict[str, Any] | None = None,
        classification: str | None = None,
        timestamp: datetime | None = None,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        merged_meta = dict(metadata_json if metadata_json is not None else (metadata or {}))
        res = self.append_event(
            centre_id=centre_id,
            device_uid=device_uid,
            event_type=event_type,
            severity=severity,
            actor_identity=actor_identity,
            process_identity=process_identity,
            description=description,
            file_path_redacted=file_path_redacted,
            paper_id=paper_id,
            paper_version=paper_version,
            metadata=merged_meta,
            timestamp=timestamp,
            event_id=event_id,
        )
        if classification:
            res["classification"] = classification
        return res
