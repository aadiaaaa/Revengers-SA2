from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import tempfile
import uuid

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.models import (
    AuditLog,
    Centre,
    SecurityAgentNonce,
    SecurityDevice,
    SecurityEvent,
    SecurityEventSync,
    SecurityIncident,
    SecurityIncidentAction,
)
from app.sentinel_agent.monitor import SentinelAgentService
from app.services.rbac_service import seed_dev_rbac_accounts
from app.services.sentinel_chain import (
    GENESIS_EVENT_HASH,
    compute_event_evidence_hash,
    normalize_utc_iso,
    sign_agent_request,
)
from app.services.sentinel_service import reset_sentinel_rate_limiter_for_tests


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signed_agent_call(
    client: TestClient,
    *,
    method: str,
    path: str,
    device_uid: str,
    priv_pem: str,
    payload: dict,
    nonce: str | None = None,
):
    body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ts_iso = normalize_utc_iso(datetime.now(timezone.utc))
    use_nonce = nonce or uuid.uuid4().hex
    sig = sign_agent_request(
        private_key_pem=priv_pem,
        method=method,
        path=path,
        device_uid=device_uid,
        timestamp_iso=ts_iso,
        nonce=use_nonce,
        body_bytes=body_bytes,
    )
    return client.request(
        method,
        path,
        content=body_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Sentinel-Device": device_uid,
            "X-Sentinel-Timestamp": ts_iso,
            "X-Sentinel-Nonce": use_nonce,
            "X-Sentinel-Signature": sig,
        },
    )


def _cleanup_sentinel(db, device_codes: list[str]) -> None:
    dev_ids = list(
        db.scalars(select(SecurityDevice.id).where(SecurityDevice.device_code.in_(device_codes))).all()
    )
    if dev_ids:
        inc_ids = list(
            db.scalars(select(SecurityIncident.id).where(SecurityIncident.device_id.in_(dev_ids))).all()
        )
        if inc_ids:
            db.execute(delete(SecurityIncidentAction).where(SecurityIncidentAction.incident_id.in_(inc_ids)))
        db.execute(delete(SecurityEvent).where(SecurityEvent.device_id.in_(dev_ids)))
        db.execute(delete(SecurityEventSync).where(SecurityEventSync.device_id.in_(dev_ids)))
        db.execute(delete(SecurityAgentNonce).where(SecurityAgentNonce.device_id.in_(dev_ids)))
        db.execute(delete(SecurityIncident).where(SecurityIncident.device_id.in_(dev_ids)))
        db.execute(delete(SecurityDevice).where(SecurityDevice.id.in_(dev_ids)))
    db.commit()


def test_ghost_sentinel_agent_chain_escalation_offline_sync_and_rbac(
    client: TestClient, admin_client
) -> None:
    reset_sentinel_rate_limiter_for_tests()
    assert admin_client.post("/api/factory/seed-benchmark?reset=false").status_code == 200

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)
        _cleanup_sentinel(db, ["SNT-CTR1-AGENT", "SNT-CTR2-AGENT"])
        centres = list(db.scalars(select(Centre).order_by(Centre.id.asc()).limit(2)).all())
        assert len(centres) == 2
        c1, c2 = centres[0], centres[1]

    admin_tok = _login(client, "superadmin", "GhostAdmin!2026")["access_token"]
    cadmin1_tok = _login(client, "centre1", "GhostCentre!2026")["access_token"]
    invig1_tok = _login(client, "invig1", "GhostInvig!2026")["access_token"]
    setter1_tok = _login(client, "setter1", "GhostSetter!2026")["access_token"]
    stu1_tok = _login(client, "student1", "GhostStudent!2026")["access_token"]

    tmp_root = Path(tempfile.mkdtemp(prefix="ghost_sentinel_test_"))
    watch_dir = tmp_root / "centre_vault"
    state_dir1 = tmp_root / "agent_state_1"
    state_dir2 = tmp_root / "agent_state_2"
    watch_dir.mkdir(parents=True, exist_ok=True)
    vault_pkg = watch_dir / "prestaged_bundle.json"
    vault_pkg.write_text('{"sealed":true,"version":1}', encoding="utf-8")

    try:
        # 1. Create offline agent keypair locally, enroll public key only with Super Admin
        agent1 = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c1.id,
            device_uid="pending",
            device_code="SNT-CTR1-AGENT",
            watch_paths=[watch_dir],
            state_dir=state_dir1,
            http_client=client,  # TestClient implements compatible httpx interface
        )
        enr1 = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c1.id,
                "device_code": "SNT-CTR1-AGENT",
                "hostname": "ctr1-vault-node",
                "os_platform": "windows",
                "service_identity": "svc-ghost-sentinel",
                "public_key_pem": agent1.pub_pem,
            },
        )
        assert enr1.status_code == 201, enr1.text
        agent1.device_uid = enr1.json()["device_uid"]
        # Record baseline while directory is clean
        assert agent1.scan_protected_storage_once() == []

        # 2. Agent authentication security checks: bad signature (401), valid + replay (409)
        bad_sig = client.post(
            "/api/sentinel/agent/heartbeat",
            json={"buffered_backlog_count": 0},
            headers={
                "X-Sentinel-Device": agent1.device_uid,
                "X-Sentinel-Timestamp": normalize_utc_iso(datetime.now(timezone.utc)),
                "X-Sentinel-Nonce": "bad-nonce-0001",
                "X-Sentinel-Signature": "AAAA",
            },
        )
        assert bad_sig.status_code == 401

        fixed_nonce = uuid.uuid4().hex
        hb_ok = _signed_agent_call(
            client,
            method="POST",
            path="/api/sentinel/agent/heartbeat",
            device_uid=agent1.device_uid,
            priv_pem=agent1.priv_pem,
            payload={"buffered_backlog_count": 0},
            nonce=fixed_nonce,
        )
        assert hb_ok.status_code == 200, hb_ok.text
        hb_replay = _signed_agent_call(
            client,
            method="POST",
            path="/api/sentinel/agent/heartbeat",
            device_uid=agent1.device_uid,
            priv_pem=agent1.priv_pem,
            payload={"buffered_backlog_count": 0},
            nonce=fixed_nonce,
        )
        assert hb_replay.status_code == 409

        # 3. Filesystem monitoring + offline buffering + local SQLite integrity check
        vault_pkg.write_text('{"sealed":true,"tampered":true}', encoding="utf-8")
        (watch_dir / "bundle_export_copy.zip").write_bytes(b"PK\x03\x04fake-export")
        fs_events = agent1.scan_protected_storage_once()
        assert len(fs_events) == 2
        ev_types = {e["event_type"] for e in fs_events}
        assert "unexpected_file_modification" in ev_types
        assert "unexpected_file_copy_export" in ev_types

        # Verify offline simulation: unreachable client preserves buffer safely without dropping events
        offline_client = httpx.Client(
            transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("offline")))
        )
        agent1._client = offline_client
        off_res = agent1.sync_pending_events()
        assert off_res["status"] == "offline_buffered"
        assert agent1.buffer.pending_count() == 2
        ok_chain, err_chain = agent1.buffer.verify_local_chain()
        assert ok_chain is True and err_chain is None
        offline_client.close()

        # Reconnect and synchronize buffered events in monotonic sequence order
        agent1._client = client
        sync_res = agent1.sync_pending_events()
        assert sync_res["status"] == "synced", sync_res
        assert sync_res["accepted_count"] == 2
        assert agent1.buffer.pending_count() == 0

        # Server-side duplicate protection: re-sending exact event batch does not duplicate records
        _, prev_tip = agent1.buffer.last_chain_tip()
        dup_retry = _signed_agent_call(
            client,
            method="POST",
            path="/api/sentinel/agent/events/sync",
            device_uid=agent1.device_uid,
            priv_pem=agent1.priv_pem,
            payload={
                "sync_batch_id": "RETRY-DUP-TEST",
                "events": [
                    {
                        "event_id": fs_events[0]["event_id"],
                        "centre_id": c1.id,
                        "sequence_number": fs_events[0]["sequence_number"],
                        "event_type": fs_events[0]["event_type"],
                        "timestamp": fs_events[0]["timestamp"],
                        "severity": fs_events[0]["severity"],
                        "actor_identity": fs_events[0]["actor_identity"],
                        "process_identity": fs_events[0]["process_identity"],
                        "file_path_redacted": fs_events[0]["file_path_redacted"],
                        "description": fs_events[0]["description"],
                        "metadata": fs_events[0]["metadata"],
                        "previous_event_hash": fs_events[0]["previous_event_hash"],
                        "evidence_hash": fs_events[0]["evidence_hash"],
                    }
                ],
            },
        )
        assert dup_retry.status_code == 200
        assert dup_retry.json()["duplicate_count"] == 1
        assert dup_retry.json()["accepted_count"] == 0

        # 4. Tamper-evident hash mismatch & sensitive-field sanitization must be rejected by server
        bad_seq_hash = agent1.buffer.last_chain_tip()[0] + 1
        tamper_ev_id = str(uuid.uuid4())
        tamper_req = _signed_agent_call(
            client,
            method="POST",
            path="/api/sentinel/agent/events",
            device_uid=agent1.device_uid,
            priv_pem=agent1.priv_pem,
            payload={
                "event_id": tamper_ev_id,
                "centre_id": c1.id,
                "sequence_number": bad_seq_hash,
                "event_type": "unauthorized_file_access",
                "timestamp": normalize_utc_iso(datetime.now(timezone.utc)),
                "severity": "medium",
                "actor_identity": "rogue",
                "process_identity": "cat.exe",
                "description": "Forged hash attempt",
                "metadata": {},
                "previous_event_hash": prev_tip,
                "evidence_hash": "f" * 64,
            },
        )
        assert tamper_req.status_code == 200
        assert tamper_req.json()["rejected_count"] == 1

        secret_ev_id = str(uuid.uuid4())
        secret_ts = normalize_utc_iso(datetime.now(timezone.utc))
        secret_hash = compute_event_evidence_hash(
            event_id=secret_ev_id,
            centre_id=c1.id,
            device_uid=agent1.device_uid,
            paper_id=None,
            paper_version=None,
            sequence_number=bad_seq_hash,
            event_type="unauthorized_file_access",
            timestamp=secret_ts,
            severity="medium",
            actor_identity="rogue",
            process_identity="python.exe",
            file_path_redacted="vault/pkg.json",
            description="Attempt with banned field",
            metadata_json={"plaintext": "leaked"},
            previous_event_hash=prev_tip,
        )
        secret_req = _signed_agent_call(
            client,
            method="POST",
            path="/api/sentinel/agent/events",
            device_uid=agent1.device_uid,
            priv_pem=agent1.priv_pem,
            payload={
                "event_id": secret_ev_id,
                "centre_id": c1.id,
                "sequence_number": bad_seq_hash,
                "event_type": "unauthorized_file_access",
                "timestamp": secret_ts,
                "severity": "medium",
                "actor_identity": "rogue",
                "process_identity": "python.exe",
                "file_path_redacted": "vault/pkg.json",
                "description": "Attempt with banned field",
                "metadata": {"plaintext": "leaked"},
                "previous_event_hash": prev_tip,
                "evidence_hash": secret_hash,
            },
        )
        assert secret_req.status_code == 200
        assert secret_req.json()["rejected_count"] == 1

        # 5. Escalation policy on a second clean device (Attempt 1 -> W1, Benign AV ignored,
        # Attempt 2 -> W2, Attempt 3 -> Critical Escalation + Flagged Centre)
        agent2 = SentinelAgentService(
            server_url="http://testserver",
            centre_id=c1.id,
            device_uid="pending2",
            device_code="SNT-CTR2-AGENT",
            watch_paths=[watch_dir],
            state_dir=state_dir2,
            http_client=client,
        )
        enr2 = client.post(
            "/api/sentinel/devices",
            headers=_hdr(admin_tok),
            json={
                "centre_id": c1.id,
                "device_code": "SNT-CTR2-AGENT",
                "hostname": "ctr1-backup-node",
                "public_key_pem": agent2.pub_pem,
            },
        )
        assert enr2.status_code == 201
        agent2.device_uid = enr2.json()["device_uid"]

        base_t = datetime.now(timezone.utc) - timedelta(minutes=10)
        # Benign AV scan must not escalate
        ev_benign = agent2.record_local_event(
            event_type="unauthorized_file_access",
            severity="medium",
            actor_identity="NT AUTHORITY\\SYSTEM",
            process_identity="MsMpEng.exe",
            file_path_redacted="vault/prestaged_bundle.json",
            description="Routine Windows Defender antivirus scan",
            metadata={"trusted_os_binary": True},
            timestamp=base_t,
        )
        # Attempt 1, 2, 3 separated by > dedup window (90s apart)
        for attempt_idx in (1, 2, 3):
            agent2.record_local_event(
                event_type="repeated_auth_failure",
                severity="medium",
                actor_identity=f"intruder-{attempt_idx}",
                process_identity="ssh-brute.exe",
                description=f"Unauthorized vault auth attempt #{attempt_idx}",
                timestamp=base_t + timedelta(seconds=90 * attempt_idx),
            )
        sync2 = agent2.sync_pending_events()
        assert sync2["status"] == "synced"
        assert sync2["accepted_count"] == 4

        # Verify benign logged without escalation, and Attempt 1 -> 2 -> 3 reached critical_escalation
        evs2 = client.get(
            f"/api/sentinel/events?device_id={enr2.json()['id']}&sort_by=sequence_number&sort_dir=asc",
            headers=_hdr(admin_tok),
        ).json()["items"]
        assert len(evs2) == 4
        assert evs2[0]["classification"] == "benign_system"
        assert evs2[0]["escalation_stage"] == "none"
        assert evs2[1]["escalation_stage"] == "warning_1"
        assert evs2[2]["escalation_stage"] == "warning_2"
        assert evs2[3]["escalation_stage"] == "critical_escalation"

        incs = client.get(f"/api/sentinel/incidents?centre_id={c1.id}", headers=_hdr(admin_tok)).json()
        crit_inc = next(i for i in incs if i["device_code"] == "SNT-CTR2-AGENT")
        assert crit_inc["severity"] == "critical"
        assert crit_inc["flagged_centre"] is True
        assert crit_inc["escalation_level"] == 3

        # Confirmed compromise immediate escalation on agent1
        comp_ev = agent1.record_local_event(
            event_type="unauthorized_key_access",
            severity="critical",
            actor_identity="rogue-user",
            process_identity="openssl.exe",
            file_path_redacted="keys/centre_x25519.pem",
            description="High-confidence unauthorized private key read",
            metadata={"high_confidence_compromise": True},
        )
        assert comp_ev["event_type"] == "unauthorized_key_access"
        sync_comp = agent1.sync_pending_events()
        assert sync_comp["accepted_count"] == 1

        # 6. Super Admin Overview & Incident Investigation Update
        ov = client.get("/api/sentinel/overview", headers=_hdr(admin_tok)).json()
        assert ov["total_devices"] >= 2
        assert ov["critical_incidents"] >= 2
        assert ov["centres_flagged"] >= 1

        det = client.get(f"/api/sentinel/incidents/{crit_inc['id']}", headers=_hdr(admin_tok)).json()
        assert len(det["events"]) == 3
        assert len(det["actions"]) >= 3

        upd = client.patch(
            f"/api/sentinel/incidents/{crit_inc['id']}",
            headers=_hdr(admin_tok),
            json={"status": "investigating", "investigation_notes": "Isolating host & auditing access."},
        )
        assert upd.status_code == 200
        assert upd.json()["incident"]["status"] == "investigating"

        # 7. Strict RBAC Enforcement across all portals
        # Centre Admin 1 -> allowed on own /api/centre/sentinel/*, blocked (403) on c2 & /api/sentinel/*
        assert client.get("/api/centre/sentinel/status", headers=_hdr(cadmin1_tok)).status_code == 200
        assert client.get(f"/api/centre/sentinel/status?centre_id={c2.id}", headers=_hdr(cadmin1_tok)).status_code == 403
        assert client.get("/api/sentinel/overview", headers=_hdr(cadmin1_tok)).status_code == 403

        # Invigilator 1 -> allowed ONLY on /api/invigilator/sentinel/alerts (no evidence hashes exposed)
        inv_alerts = client.get("/api/invigilator/sentinel/alerts", headers=_hdr(invig1_tok))
        assert inv_alerts.status_code == 200
        assert len(inv_alerts.json()) >= 1
        assert "evidence_hash" not in json.dumps(inv_alerts.json())
        assert client.get("/api/sentinel/events", headers=_hdr(invig1_tok)).status_code == 403
        assert client.get("/api/centre/sentinel/status", headers=_hdr(invig1_tok)).status_code == 403

        # Setter & Student -> blocked from ALL sentinel routes
        assert client.get("/api/sentinel/overview", headers=_hdr(setter1_tok)).status_code == 403
        assert client.get("/api/sentinel/overview", headers=_hdr(stu1_tok)).status_code == 403
        assert client.get("/api/centre/sentinel/status", headers=_hdr(stu1_tok)).status_code == 403
        assert client.get("/api/invigilator/sentinel/alerts", headers=_hdr(stu1_tok)).status_code == 403
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
        with get_session_factory()() as db:
            _cleanup_sentinel(db, ["SNT-CTR1-AGENT", "SNT-CTR2-AGENT"])
