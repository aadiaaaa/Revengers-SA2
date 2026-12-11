"""Stage 10: Strictly Isolated & Explicit SIMULATED Chaos Drill Engine."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import shutil
import struct
import tempfile
import time
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChaosDrillRun
from app.sentinel_agent.buffer import LocalSentinelBuffer
from app.services.crypto_vault import decrypt_aes_gcm, encrypt_aes_gcm
from app.services.duress_cosign import hash_duress_pin
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.merkle_tree import BinaryMerkleTree, compute_leaf_hash
from app.services.rbac_service import record_audit_log, verify_password
from app.services.screen_watermark import (
    _compute_wm_hmac,
    _decode_png_to_gray,
    _extract_payload_from_gray,
    render_watermarked_test_png,
)
from app.services.sms_capsule import (
    build_and_sign_capsule,
    decode_capsule_input,
    encode_capsule_b64url,
    encode_sms_segments,
    parse_and_verify_capsule_signature,
    SmsSegmentReassembler,
)


def _run_compromise_to_recovery_sim(offline_centre_count: int) -> dict[str, Any]:
    scratch = Path(tempfile.mkdtemp(prefix="gp_chaos_c2r_"))
    try:
        t0 = time.perf_counter()
        buf = LocalSentinelBuffer(scratch)
        buf.append_event(
            centre_id=9991,
            device_uid="SIM-DEV-001",
            event_type="unauthorized_file_access",
            severity="critical",
            actor_identity="SIMULATED_PROCESS",
            process_identity="sim_exfil.exe",
            description="SIMULATED tamper event for chaos drill measurement",
        )
        chain_ok, chain_err = buf.verify_chain()
        t_det = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        # Simulate Merkle root commitment & AES-256-GCM re-wrap for replacement versions
        priv = Ed25519PrivateKey.generate()
        pub = priv.public_key()
        leaves = [
            compute_leaf_hash(
                {
                    "exam_id": 9999,
                    "centre_id": 1000 + i,
                    "paper_id": 5000 + i,
                    "package_id": 8000 + i,
                    "package_version": 2,
                    "question_set_hash": sha256_hex(f"SIM-SET-{i}".encode()),
                    "encrypted_package_hash": sha256_hex(f"SIM-PKG-{i}".encode()),
                    "registry_version": 2,
                }
            )
            for i in range(max(1, min(100, offline_centre_count)))
        ]
        tree = BinaryMerkleTree(leaves)
        sig = priv.sign(tree.root.encode("ascii"))
        pub.verify(sig, tree.root.encode("ascii"))
        t_cont = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        kc = os.urandom(32)
        kp = os.urandom(32)
        aad = canonical_json_bytes({"sim": True, "merkle_root": tree.root})
        enc = encrypt_aes_gcm(kc, kp, aad)
        unwrapped = decrypt_aes_gcm(kc, enc.nonce, enc.ciphertext, enc.tag, aad)
        assert unwrapped == kp
        t_rec = (time.perf_counter() - t2) * 1000.0

        checks = {
            "simulated_chain_verified": chain_ok,
            "simulated_chain_error": chain_err,
            "simulated_merkle_leaves": len(leaves),
            "simulated_merkle_root": tree.root,
            "simulated_ed25519_root_ok": True,
            "simulated_aes_gcm_rewrap_ok": True,
        }
        return {
            "detection_latency_ms": round(t_det, 3),
            "containment_latency_ms": round(t_cont, 3),
            "recovery_latency_ms": round(t_rec, 3),
            "total_ttr_ms": round(t_det + t_cont + t_rec, 3),
            "score_pct": 100.0 if chain_ok else 0.0,
            "details": checks,
        }
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _run_offline_sms_surge_sim(centre_count: int) -> dict[str, Any]:
    count = max(1, min(150, centre_count))
    t0 = time.perf_counter()
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    kc = os.urandom(32)
    kp = os.urandom(32)
    t_prep = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    reassembled_ok = 0
    max_cap_bytes = 0
    now_ts = int(time.time())
    for i in range(count):
        raw_cap = build_and_sign_capsule(
            centre_id=2000 + i,
            exam_id=9999,
            paper_id=7000 + i,
            paper_version=1,
            epoch=1 + i,
            valid_from_ts=now_ts - 60,
            valid_until_ts=now_ts + 3600,
            pkg_hash_prefix=sha256_hex(f"SIM-ADV-{i}".encode())[:32],
            kc_bytes=kc,
            kp_bytes=kp,
            release_signing_priv=priv,
        )
        max_cap_bytes = max(max_cap_bytes, len(raw_cap))
        b64 = encode_capsule_b64url(raw_cap)
        segs = encode_sms_segments(b64, capsule_code=f"SIM-{i:03d}")
        reasm = SmsSegmentReassembler(timeout_seconds=60)
        reasm.ingest_segment(segs[-1], now_ts=now_ts)
        got_bytes = reasm.ingest_segment(segs[0], now_ts=now_ts)
        if got_bytes is not None:
            parsed = parse_and_verify_capsule_signature(decode_capsule_input(got_bytes), pub)
            if parsed.centre_id == 2000 + i:
                reassembled_ok += 1
    t_rec = (time.perf_counter() - t1) * 1000.0
    score = round(100.0 * reassembled_ok / count, 2)
    return {
        "detection_latency_ms": round(t_prep, 3),
        "containment_latency_ms": 0.0,
        "recovery_latency_ms": round(t_rec, 3),
        "total_ttr_ms": round(t_prep + t_rec, 3),
        "score_pct": score,
        "details": {
            "simulated_centres": count,
            "reassembled_and_verified": reassembled_ok,
            "max_capsule_bytes": max_cap_bytes,
            "within_200b_budget": max_cap_bytes <= 200,
        },
    }


def _run_watermark_attribution_sim() -> dict[str, Any]:
    t0 = time.perf_counter()
    body12 = struct.pack("!HHIB3s", 9999, 1, 12345, 1, b"\xab\xcd\xef")
    payload = body12 + _compute_wm_hmac(body12)
    png_bytes = render_watermarked_test_png(payload.hex(), width=288, height=288, modulation_strength=20)
    t_render = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    gray = _decode_png_to_gray(png_bytes)
    # 220x220 cropped region simulating cropped screenshot leak
    cropped = gray[35:255, 25:245]
    recovered, conf = _extract_payload_from_gray(cropped)
    t_dec = (time.perf_counter() - t1) * 1000.0
    ok = recovered == payload
    return {
        "detection_latency_ms": round(t_render, 3),
        "containment_latency_ms": 0.0,
        "recovery_latency_ms": round(t_dec, 3),
        "total_ttr_ms": round(t_render + t_dec, 3),
        "score_pct": 100.0 if ok else 0.0,
        "details": {
            "crop_recovery_ok": ok,
            "confidence": conf,
            "payload_hex": payload.hex(),
        },
    }


def _run_duress_lockdown_sim() -> dict[str, Any]:
    t0 = time.perf_counter()
    pin_hash = hash_duress_pin("774411")
    matched = verify_password("774411", pin_hash)
    wrong_rejected = not verify_password("000000", pin_hash)
    t_ver = (time.perf_counter() - t0) * 1000.0
    ok = matched and wrong_rejected and "774411" not in pin_hash
    return {
        "detection_latency_ms": round(t_ver, 3),
        "containment_latency_ms": 0.0,
        "recovery_latency_ms": 0.0,
        "total_ttr_ms": round(t_ver, 3),
        "score_pct": 100.0 if ok else 0.0,
        "details": {
            "scrypt_duress_verified": matched,
            "wrong_pin_rejected": wrong_rejected,
            "live_exam_tables_mutated": False,
        },
    }


def execute_chaos_drill(
    db: Session,
    *,
    scenario_type: str,
    offline_centre_count: int = 50,
    exam_id: int | None = None,
    actor_username: str = "superadmin",
) -> dict[str, Any]:
    """
    Execute an explicitly labelled [SIMULATED] resilience verification drill in isolated memory/temp dirs.
    Never modifies live exam, paper, question, or incident records.
    """
    if scenario_type == "compromise_to_recovery":
        out = _run_compromise_to_recovery_sim(offline_centre_count)
    elif scenario_type == "offline_sms_surge":
        out = _run_offline_sms_surge_sim(offline_centre_count)
    elif scenario_type == "watermark_attribution":
        out = _run_watermark_attribution_sim()
    elif scenario_type == "duress_lockdown_drill":
        out = _run_duress_lockdown_sim()
    else:
        raise HTTPException(status_code=422, detail=f"Unsupported chaos scenario_type: {scenario_type}")

    drill_status = "completed" if out["score_pct"] >= 99.0 else "failed"
    row = ChaosDrillRun(
        drill_code=f"DRILL-SIM-{secrets.token_hex(4).upper()}",
        scenario_type=scenario_type,
        is_simulated=True,
        status=drill_status,
        exam_id=exam_id,
        config_json={"offline_centre_count": offline_centre_count, "isolated_scratch": True},
        results_json={**out["details"], "simulation_label": "[SIMULATED DRILL — NO LIVE DATA MUTATED]"},
        detection_latency_ms=out["detection_latency_ms"],
        containment_latency_ms=out["containment_latency_ms"],
        recovery_latency_ms=out["recovery_latency_ms"],
        total_ttr_ms=out["total_ttr_ms"],
        score_pct=out["score_pct"],
        created_by=actor_username,
    )
    db.add(row)
    db.flush()
    record_audit_log(
        db,
        action="chaos_drill_executed",
        resource_type="chaos_drill_run",
        resource_id=row.drill_code,
        actor_username=actor_username,
        actor_role="SUPER_ADMIN",
        outcome="success",
        details={"scenario_type": scenario_type, "is_simulated": True, "score_pct": row.score_pct},
    )
    db.commit()
    db.refresh(row)
    return drill_to_dict(row)


def drill_to_dict(row: ChaosDrillRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "drill_code": row.drill_code,
        "scenario_type": row.scenario_type,
        "is_simulated": row.is_simulated,
        "simulation_badge": "SIMULATED",
        "status": row.status,
        "exam_id": row.exam_id,
        "config": row.config_json,
        "results": row.results_json,
        "detection_latency_ms": row.detection_latency_ms,
        "containment_latency_ms": row.containment_latency_ms,
        "recovery_latency_ms": row.recovery_latency_ms,
        "total_ttr_ms": row.total_ttr_ms,
        "score_pct": row.score_pct,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat(),
    }


def list_chaos_drills(db: Session) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(ChaosDrillRun).order_by(ChaosDrillRun.id.desc()).limit(50)).all())
    return [drill_to_dict(r) for r in rows]
