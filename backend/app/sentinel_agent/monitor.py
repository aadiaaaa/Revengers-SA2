"""GHOST SENTINEL Phase 1 — Dedicated Centre-Side Monitoring Service, OS Audit Probe & Sync Worker."""

from __future__ import annotations

from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import time
from typing import Any
import uuid

import httpx

from app.config import _restrict_file_permissions
from app.sentinel_agent.buffer import LocalSentinelBuffer
from app.services.sentinel_chain import normalize_utc_iso, sign_agent_request

_COPY_EXPORT_SUFFIXES = (".zip", ".tar", ".gz", ".7z", ".bak", ".copy", ".export", ".dump")
_KEY_FILE_MARKERS = (".pem", ".key", "master_secret", "trustee", "x25519")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def probe_audit_capabilities() -> dict[str, Any]:
    """
    Detect available OS audit facilities honestly without elevating privileges or mocking access.
    """
    sys_name = platform.system().lower()
    caps: dict[str, Any] = {
        "os": platform.platform(),
        "service_user": getpass.getuser(),
        "filesystem_baseline_sha256": True,
        "windows_security_eventlog": False,
        "linux_auditd_log": False,
    }
    if "windows" in sys_name and shutil.which("wevtutil"):
        try:
            proc = subprocess.run(
                ["wevtutil", "gli", "Security"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            caps["windows_security_eventlog"] = proc.returncode == 0
        except Exception:
            caps["windows_security_eventlog"] = False
    elif "linux" in sys_name:
        audit_log = Path("/var/log/audit/audit.log")
        caps["linux_auditd_log"] = audit_log.exists() and os.access(audit_log, os.R_OK)
    return caps


def redact_protected_path(target: Path, roots: list[Path]) -> str:
    resolved = target.resolve()
    for r in roots:
        try:
            rel = resolved.relative_to(r.resolve())
            return f"{r.name}/{rel.as_posix()}"
        except ValueError:
            continue
    return resolved.name


class SentinelAgentService:
    """
    Dedicated centre-side agent monitoring protected encrypted examination storage, maintaining
    a tamper-evident hash-chained SQLite buffer, and synchronizing with central GHOST SENTINEL.
    """

    def __init__(
        self,
        *,
        server_url: str,
        centre_id: int,
        device_uid: str,
        device_code: str,
        watch_paths: list[str | Path],
        state_dir: str | Path,
        http_client: httpx.Client | None = None,
        agent_version: str = "1.0.0",
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.centre_id = int(centre_id)
        self.device_uid = device_uid
        self.device_code = device_code
        self.watch_paths = [Path(p).resolve() for p in watch_paths]
        self.buffer = LocalSentinelBuffer(state_dir)
        self.buffer.set_meta("device_uid", device_uid)
        self.priv_pem, self.pub_pem, self.key_fingerprint = self.buffer.ensure_device_keypair()
        self.agent_version = agent_version
        self.service_identity = f"{getpass.getuser()}@{socket.gethostname()}"
        self.audit_capability = probe_audit_capabilities()
        self._client = http_client or httpx.Client(timeout=10.0)
        self._owns_client = http_client is None
        self._baseline_path = self.buffer.state_dir / "file_baseline.json"

    def close(self) -> None:
        self._mark_clean_shutdown()
        if self._owns_client:
            self._client.close()

    def _signed_headers(self, method: str, api_path: str, body_bytes: bytes) -> dict[str, str]:
        ts_iso = normalize_utc_iso(datetime.now(timezone.utc))
        nonce = uuid.uuid4().hex
        sig = sign_agent_request(
            private_key_pem=self.priv_pem,
            method=method,
            path=api_path,
            device_uid=self.device_uid,
            timestamp_iso=ts_iso,
            nonce=nonce,
            body_bytes=body_bytes,
        )
        return {
            "Content-Type": "application/json",
            "X-Sentinel-Device": self.device_uid,
            "X-Sentinel-Timestamp": ts_iso,
            "X-Sentinel-Nonce": nonce,
            "X-Sentinel-Signature": sig,
        }

    def check_runtime_tampering(self) -> list[dict[str, Any]]:
        """Detect unclean prior termination, out-of-band buffer modification, or missing baseline."""
        emitted: list[dict[str, Any]] = []
        ok_chain, chain_err = self.buffer.verify_local_chain()
        if not ok_chain:
            emitted.append(
                self.record_local_event(
                    event_type="monitoring_service_interruption_or_tampering",
                    severity="critical",
                    actor_identity="local-host",
                    process_identity="sentinel-integrity-check",
                    description=f"Local event buffer integrity violation: {chain_err}",
                    metadata={"high_confidence_compromise": True, "reason": chain_err},
                )
            )

        if self.buffer.marker_path.exists():
            try:
                state = json.loads(self.buffer.marker_path.read_text(encoding="utf-8"))
                if state.get("running") is True:
                    emitted.append(
                        self.record_local_event(
                            event_type="monitoring_service_interruption_or_tampering",
                            severity="high",
                            actor_identity="local-host",
                            process_identity="sentinel-lifecycle-watch",
                            description="Monitoring agent restarted after unexpected/unclean interruption.",
                            metadata={
                                "previous_pid": state.get("pid"),
                                "last_started_at": state.get("started_at"),
                                "high_confidence_compromise": True,
                            },
                        )
                    )
            except Exception:
                pass

        self.buffer.marker_path.write_text(
            json.dumps(
                {
                    "running": True,
                    "pid": os.getpid(),
                    "started_at": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        _restrict_file_permissions(self.buffer.marker_path)
        return emitted

    def _mark_clean_shutdown(self) -> None:
        if self.buffer.marker_path.exists():
            try:
                state = json.loads(self.buffer.marker_path.read_text(encoding="utf-8"))
            except Exception:
                state = {}
            state["running"] = False
            state["stopped_at"] = datetime.now(timezone.utc).isoformat()
            self.buffer.marker_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def _scan_snapshot(self) -> dict[str, dict[str, Any]]:
        snap: dict[str, dict[str, Any]] = {}
        for root in self.watch_paths:
            if not root.exists():
                continue
            for p in sorted(root.rglob("*")):
                if p.is_dir():
                    continue
                redacted = redact_protected_path(p, self.watch_paths)
                try:
                    st = p.stat()
                    snap[redacted] = {
                        "sha256": _file_sha256(p),
                        "size": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "is_key": any(m in p.name.lower() for m in _KEY_FILE_MARKERS),
                        "is_export_artifact": p.suffix.lower() in _COPY_EXPORT_SUFFIXES
                        or "copy" in p.name.lower(),
                    }
                except OSError:
                    continue
        return snap

    def scan_protected_storage_once(self) -> list[dict[str, Any]]:
        """
        Compare current protected examination-paper vaults & key files against baseline
        checksums to detect unexpected modifications, export artifacts, deletions, or key tampering.
        """
        current = self._scan_snapshot()
        if not self._baseline_path.exists():
            self._baseline_path.write_text(json.dumps(current, indent=2, sort_keys=True), encoding="utf-8")
            _restrict_file_permissions(self._baseline_path)
            return []

        previous = json.loads(self._baseline_path.read_text(encoding="utf-8"))
        emitted: list[dict[str, Any]] = []

        # 1. Detect deletions / missing protected files
        for rel_path, prev_info in previous.items():
            if rel_path not in current:
                is_key = bool(prev_info.get("is_key"))
                ev_type = "unauthorized_key_access" if is_key else "suspicious_file_deletion_or_replacement"
                emitted.append(
                    self.record_local_event(
                        event_type=ev_type,
                        severity="critical" if is_key else "high",
                        actor_identity=self.service_identity,
                        process_identity="filesystem-integrity-observer",
                        file_path_redacted=rel_path,
                        description=f"Protected file removed from monitored vault: {rel_path}",
                        metadata={"prev_sha256": prev_info.get("sha256"), "high_confidence_compromise": is_key},
                    )
                )

        # 2. Detect modifications and unexpected export/copy artifacts
        for rel_path, cur_info in current.items():
            if rel_path not in previous:
                if cur_info.get("is_export_artifact"):
                    emitted.append(
                        self.record_local_event(
                            event_type="unexpected_file_copy_export",
                            severity="high",
                            actor_identity=self.service_identity,
                            process_identity="filesystem-integrity-observer",
                            file_path_redacted=rel_path,
                            description=f"Unexpected archive/copy artifact appeared in protected directory: {rel_path}",
                            metadata={"sha256": cur_info["sha256"], "size": cur_info["size"]},
                        )
                    )
                elif cur_info.get("is_key"):
                    emitted.append(
                        self.record_local_event(
                            event_type="unauthorized_key_access",
                            severity="critical",
                            actor_identity=self.service_identity,
                            process_identity="filesystem-integrity-observer",
                            file_path_redacted=rel_path,
                            description=f"Unregistered key material file created in protected store: {rel_path}",
                            metadata={"sha256": cur_info["sha256"], "high_confidence_compromise": True},
                        )
                    )
            else:
                prev_info = previous[rel_path]
                if cur_info["sha256"] != prev_info["sha256"]:
                    is_key = bool(cur_info.get("is_key"))
                    ev_type = "unauthorized_key_access" if is_key else "unexpected_file_modification"
                    emitted.append(
                        self.record_local_event(
                            event_type=ev_type,
                            severity="critical" if is_key else "high",
                            actor_identity=self.service_identity,
                            process_identity="filesystem-integrity-observer",
                            file_path_redacted=rel_path,
                            description=f"Protected file checksum changed unexpectedly: {rel_path}",
                            metadata={
                                "previous_sha256": prev_info["sha256"],
                                "observed_sha256": cur_info["sha256"],
                                "high_confidence_compromise": is_key,
                            },
                        )
                    )

        self._baseline_path.write_text(json.dumps(current, indent=2, sort_keys=True), encoding="utf-8")
        _restrict_file_permissions(self._baseline_path)
        return emitted

    def record_local_event(
        self,
        *,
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
    ) -> dict[str, Any]:
        return self.buffer.append_event(
            centre_id=self.centre_id,
            device_uid=self.device_uid,
            event_type=event_type,
            severity=severity,
            actor_identity=actor_identity,
            process_identity=process_identity,
            description=description,
            file_path_redacted=file_path_redacted,
            paper_id=paper_id,
            paper_version=paper_version,
            metadata=metadata,
            timestamp=timestamp,
        )

    def send_heartbeat(self) -> dict[str, Any] | None:
        api_path = "/api/sentinel/agent/heartbeat"
        payload = {
            "buffered_backlog_count": self.buffer.pending_count(),
            "agent_version": self.agent_version,
            "service_identity": self.service_identity,
            "os_platform": platform.system().lower(),
            "audit_capability": self.audit_capability,
        }
        body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = self._signed_headers("POST", api_path, body_bytes)
        try:
            res = self._client.post(f"{self.server_url}{api_path}", content=body_bytes, headers=headers)
            if res.status_code == 200:
                return res.json()
        except httpx.HTTPError:
            return None
        return None

    def sync_pending_events(self, *, batch_size: int = 100) -> dict[str, Any]:
        """
        Synchronize buffered events to central GHOST SENTINEL in monotonic sequence order.
        Preserves local buffer untouched if offline/unreachable so retries never lose events.
        """
        pending = self.buffer.pending_events(limit=batch_size)
        if not pending:
            return {"status": "idle", "synced": 0, "pending": 0}

        api_path = "/api/sentinel/agent/events/sync"
        payload = {
            "sync_batch_id": f"BATCH-{self.device_code}-{uuid.uuid4().hex[:8].upper()}",
            "events": pending,
        }
        body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = self._signed_headers("POST", api_path, body_bytes)
        try:
            res = self._client.post(f"{self.server_url}{api_path}", content=body_bytes, headers=headers)
        except httpx.HTTPError as exc:
            return {
                "status": "offline_buffered",
                "error": str(exc),
                "pending": self.buffer.pending_count(),
            }

        if res.status_code >= 500:
            return {
                "status": "retry_later",
                "http_status": res.status_code,
                "pending": self.buffer.pending_count(),
            }
        if res.status_code >= 400:
            return {
                "status": "auth_or_validation_error",
                "http_status": res.status_code,
                "detail": res.text,
                "pending": self.buffer.pending_count(),
            }

        data = res.json()
        self.buffer.mark_sync_outcomes(data.get("results", []))
        return {
            "status": "synced",
            "accepted_count": data.get("accepted_count", 0),
            "duplicate_count": data.get("duplicate_count", 0),
            "rejected_count": data.get("rejected_count", 0),
            "pending": self.buffer.pending_count(),
            "synced_at": data.get("synced_at"),
        }

    def run_loop(self, *, poll_seconds: int = 10, max_iterations: int | None = None) -> None:
        self.check_runtime_tampering()
        count = 0
        try:
            while max_iterations is None or count < max_iterations:
                self.scan_protected_storage_once()
                self.send_heartbeat()
                self.sync_pending_events()
                count += 1
                if max_iterations is not None and count >= max_iterations:
                    break
                time.sleep(poll_seconds)
        finally:
            self._mark_clean_shutdown()
