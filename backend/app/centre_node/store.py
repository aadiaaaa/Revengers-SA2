"""Local SQLite store for an offline centre node (no PostgreSQL, no network required)."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid

from app.config import _restrict_file_permissions
from app.services.offline_records import GENESIS_HASH, record_hash

_LOCK = threading.RLock()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class NodeStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        _restrict_file_permissions(self.state_dir)
        self.agent_dir = self.state_dir / "agent"
        self.vault_dir = self.state_dir / "vault"
        self.db_path = self.state_dir / "centre_node.db"
        self._init()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def _init(self) -> None:
        with _LOCK, self._conn() as c:
            c.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY, email TEXT, user_id INTEGER, role_code TEXT,
                    full_name TEXT, password_hash TEXT, assignment_id INTEGER, active INTEGER DEFAULT 1);
                CREATE TABLE IF NOT EXISTS assignments (
                    assignment_id INTEGER PRIMARY KEY, info TEXT NOT NULL,
                    started_at TEXT, expires_at TEXT, submitted_at TEXT,
                    submission_status TEXT NOT NULL DEFAULT 'not_started',
                    responses TEXT NOT NULL DEFAULT '{}', timings TEXT NOT NULL DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS tokens (token_hash TEXT PRIMARY KEY, username TEXT, expires_at TEXT);
                CREATE TABLE IF NOT EXISTS records (
                    seq INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, type TEXT NOT NULL,
                    assignment_id INTEGER, payload TEXT NOT NULL, created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL, hash TEXT NOT NULL,
                    sync_status TEXT NOT NULL DEFAULT 'pending', sync_note TEXT);
                """
            )
        try:
            _restrict_file_permissions(self.db_path)
        except Exception:
            pass

    # -- meta ---------------------------------------------------------------
    def get(self, key: str, default: str | None = None) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row["v"] if row else default

    def set(self, key: str, value: str) -> None:
        with _LOCK, self._conn() as c:
            c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))

    # -- provisioning --------------------------------------------------------
    def load_bundle(self, bundle: dict[str, Any]) -> dict[str, int]:
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        centre_code = bundle["centre"]["code"]
        c_dir = self.vault_dir / centre_code
        c_dir.mkdir(parents=True, exist_ok=True)
        for name, text in bundle["vault_files"].items():
            if "/" in name or "\\" in name or ".." in name:
                raise ValueError(f"Unsafe vault file name {name!r}")
            p = c_dir / name
            p.write_text(text, encoding="utf-8")
            _restrict_file_permissions(p)
        with _LOCK, self._conn() as c:
            c.execute("DELETE FROM users")
            for a in bundle["assignments"]:
                u = a["user"]
                c.execute(
                    "INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?,?,?)",
                    (u["username"].lower(), (u.get("email") or "").lower(), u["id"], "STUDENT",
                     u["full_name"], u["password_hash"], a["assignment_id"], 1 if u.get("active", True) else 0),
                )
                info = {k: v for k, v in a.items() if k not in ("user", "responses", "submission_status")}
                c.execute(
                    """INSERT INTO assignments(assignment_id, info, submission_status, responses)
                       VALUES (?,?,?,?) ON CONFLICT(assignment_id) DO UPDATE SET info=excluded.info""",
                    (a["assignment_id"], json.dumps(info), a.get("submission_status", "not_started"),
                     json.dumps(a.get("responses") or {})),
                )
            for s in bundle["staff"]:
                c.execute(
                    "INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?,?,?)",
                    (s["username"].lower(), (s.get("email") or "").lower(), s["id"], s["role_code"],
                     s["full_name"], s["password_hash"], None, 1),
                )
        self.set("centre", json.dumps(bundle["centre"]))
        self.set("exam", json.dumps(bundle["exam"]))
        self.set("device_uid", bundle["device_uid"])
        self.set("provisioned_at", bundle["issued_at"])
        self.set("exam_status", self.get("exam_status") or "locked")
        return {"assignments": len(bundle["assignments"]), "staff": len(bundle["staff"])}

    # -- users / tokens -------------------------------------------------------
    def find_user(self, ident: str) -> sqlite3.Row | None:
        ident = ident.strip().lower()
        with self._conn() as c:
            return c.execute("SELECT * FROM users WHERE username=? OR email=?", (ident, ident)).fetchone()

    def issue_token(self, username: str, expires_at: datetime) -> str:
        raw = "gpnode_" + uuid.uuid4().hex + uuid.uuid4().hex
        with _LOCK, self._conn() as c:
            c.execute("INSERT INTO tokens VALUES (?,?,?)",
                      (hashlib.sha256(raw.encode()).hexdigest(), username, expires_at.isoformat()))
        return raw

    def resolve_token(self, raw: str) -> sqlite3.Row | None:
        with self._conn() as c:
            t = c.execute("SELECT * FROM tokens WHERE token_hash=?",
                          (hashlib.sha256(raw.encode()).hexdigest(),)).fetchone()
            if t is None or datetime.fromisoformat(t["expires_at"]) < utc_now():
                return None
            return c.execute("SELECT * FROM users WHERE username=?", (t["username"],)).fetchone()

    def revoke_token(self, raw: str) -> None:
        with _LOCK, self._conn() as c:
            c.execute("DELETE FROM tokens WHERE token_hash=?", (hashlib.sha256(raw.encode()).hexdigest(),))

    # -- assignments ----------------------------------------------------------
    def get_assignment(self, assignment_id: int) -> dict[str, Any] | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM assignments WHERE assignment_id=?", (assignment_id,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["info"] = json.loads(d["info"])
        d["responses"] = json.loads(d["responses"])
        d["timings"] = json.loads(d["timings"])
        return d

    def update_assignment(self, assignment_id: int, **fields: Any) -> None:
        sets, vals = [], []
        for k, v in fields.items():
            sets.append(f"{k}=?")
            vals.append(json.dumps(v) if k in ("responses", "timings") else v)
        with _LOCK, self._conn() as c:
            c.execute(f"UPDATE assignments SET {', '.join(sets)} WHERE assignment_id=?", (*vals, assignment_id))

    def list_assignments(self) -> list[dict[str, Any]]:
        with self._conn() as c:
            ids = [r[0] for r in c.execute("SELECT assignment_id FROM assignments").fetchall()]
        return [a for a in (self.get_assignment(i) for i in ids) if a]

    # -- tamper-evident exam records ---------------------------------------------
    def append_record(self, rtype: str, assignment_id: int | None, payload: dict[str, Any]) -> dict[str, Any]:
        with _LOCK, self._conn() as c:
            last = c.execute("SELECT seq, hash FROM records ORDER BY seq DESC LIMIT 1").fetchone()
            seq = (last["seq"] + 1) if last else 1
            prev = last["hash"] if last else GENESIS_HASH
            rec = {
                "seq": seq,
                "uid": uuid.uuid4().hex,
                "type": rtype,
                "assignment_id": assignment_id,
                "payload": payload,
                "created_at": utc_now().isoformat(),
            }
            rec["prev_hash"] = prev
            rec["hash"] = record_hash(prev, rec)
            c.execute(
                "INSERT INTO records(seq,uid,type,assignment_id,payload,created_at,prev_hash,hash) VALUES (?,?,?,?,?,?,?,?)",
                (seq, rec["uid"], rtype, assignment_id, json.dumps(payload), rec["created_at"], prev, rec["hash"]),
            )
        return rec

    def _row_to_record(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "seq": r["seq"], "uid": r["uid"], "type": r["type"], "assignment_id": r["assignment_id"],
            "payload": json.loads(r["payload"]), "created_at": r["created_at"],
            "prev_hash": r["prev_hash"], "hash": r["hash"],
        }

    def pending_records(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM records WHERE sync_status='pending' ORDER BY seq LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def mark_synced(self, results: list[dict[str, Any]]) -> None:
        with _LOCK, self._conn() as c:
            for res in results:
                status = {"accepted": "synced", "duplicate": "synced"}.get(res.get("status"), "rejected")
                c.execute("UPDATE records SET sync_status=?, sync_note=? WHERE uid=?",
                          (status, res.get("reason") or res.get("note") or res.get("status"), res["uid"]))

    def verify_chain(self) -> tuple[bool, str | None]:
        prev = GENESIS_HASH
        with self._conn() as c:
            for r in c.execute("SELECT * FROM records ORDER BY seq").fetchall():
                rec = self._row_to_record(r)
                if rec["prev_hash"] != prev or record_hash(prev, rec) != rec["hash"]:
                    return False, f"Record chain broken at seq {rec['seq']}"
                prev = rec["hash"]
        return True, None

    def record_counts(self) -> dict[str, int]:
        with self._conn() as c:
            return {r[0]: r[1] for r in c.execute("SELECT sync_status, COUNT(*) FROM records GROUP BY sync_status")}
