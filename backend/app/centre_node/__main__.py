"""VAYRON centre node CLI.

Offline centre (Laptop 4):
  init       create the device Ed25519 key (enroll its public key in Super Admin > Sentinel)
  provision  download the encrypted centre bundle from the central server (while connected)
  unlock     verify + unlock the trustee-authorized release capsule locally (two-person)
  control    open / pause / resume / end the local exam session (invigilator)
  serve      serve the exam to students on the local network
  status     show local state, record chain and sync backlog
  sync       upload exam records + Sentinel events to the central server (after reconnecting)

Online centre (Laptop 3):
  relay      forward student traffic to the central server
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
from pathlib import Path
import sys
import uuid

import httpx

DEFAULT_STATE = str(Path(__file__).resolve().parents[2] / ".centre_node")


def _store(args):
    from app.centre_node.store import NodeStore

    return NodeStore(args.state_dir)


def _signed_post(store, server: str, api_path: str, payload: dict, client=None) -> httpx.Response:
    from datetime import datetime, timezone

    from app.sentinel_agent.buffer import LocalSentinelBuffer
    from app.services.sentinel_chain import normalize_utc_iso, sign_agent_request

    device_uid = store.get("device_uid") or store.get("pending_device_uid")
    if not device_uid:
        raise SystemExit("Device UID unknown: pass --device-uid during provision.")
    priv_pem, _, _ = LocalSentinelBuffer(store.agent_dir).ensure_device_keypair()
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ts = normalize_utc_iso(datetime.now(timezone.utc))
    nonce = uuid.uuid4().hex
    sig = sign_agent_request(private_key_pem=priv_pem, method="POST", path=api_path, device_uid=device_uid,
                             timestamp_iso=ts, nonce=nonce, body_bytes=body)
    headers = {"Content-Type": "application/json", "X-Sentinel-Device": device_uid,
               "X-Sentinel-Timestamp": ts, "X-Sentinel-Nonce": nonce, "X-Sentinel-Signature": sig}
    if client is not None:
        return client.post(api_path, content=body, headers=headers)
    return httpx.post(f"{server.rstrip('/')}{api_path}", content=body, headers=headers, timeout=60)


def _staff_check(store, role: str, prompt: str):
    from app.services.rbac_service import verify_password

    ident = input(f"{prompt} username: ").strip()
    u = store.find_user(ident)
    pwd = getpass.getpass(f"{prompt} password: ")
    if u is None or u["role_code"] != role or not verify_password(pwd, u["password_hash"]):
        raise SystemExit(f"{prompt} authorization failed.")
    return u


def cmd_init(args) -> int:
    from app.sentinel_agent.buffer import LocalSentinelBuffer

    store = _store(args)
    _, pub, fp = LocalSentinelBuffer(store.agent_dir).ensure_device_keypair()
    out = store.state_dir / "device_public_key.pem"
    out.write_text(pub, encoding="utf-8")
    print(json.dumps({"state_dir": str(store.state_dir), "public_key_file": str(out), "fingerprint": fp}, indent=2))
    print("\nEnroll this public key on Laptop 1: Super Admin > VAYRON Sentinel > Enroll device "
          "(centre = the offline centre). Use the returned device UID with `provision --device-uid`.")
    return 0


def cmd_provision(args) -> int:
    store = _store(args)
    admin = input("Centre admin username: ").strip()
    pwd = getpass.getpass("Centre admin password: ")
    try:
        out = provision_node(store, args.server, args.exam_id, args.device_uid, admin, pwd)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


def provision_node(store, server: str, exam_id: int, device_uid: str, admin: str, pwd: str, client=None) -> dict:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    store.set("pending_device_uid", device_uid)
    eph = X25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        eph.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    r = _signed_post(store, server, "/api/sentinel/agent/offline-provisioning",
                     {"exam_id": exam_id, "admin_identifier": admin, "admin_password": pwd,
                      "x25519_public_key_b64": pub_b64}, client=client)
    if r.status_code != 200:
        raise RuntimeError(f"Provisioning failed ({r.status_code}): {r.text}")
    d = r.json()
    shared = eph.exchange(X25519PublicKey.from_public_bytes(base64.b64decode(d["server_x25519_public_key_b64"])))
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
               info=b"GHOST-OFFLINE-CENTRE-PROVISION-V1").derive(shared)
    plain = AESGCM(key).decrypt(base64.b64decode(d["nonce_b64"]), base64.b64decode(d["ciphertext_b64"]),
                                d["aad"].encode("utf-8"))
    import hashlib

    if hashlib.sha256(plain).hexdigest() != d["bundle_sha256"]:
        raise SystemExit("Bundle integrity check failed.")
    bundle = json.loads(plain)
    if bundle.get("device_uid") != device_uid:
        raise SystemExit("Bundle is bound to a different device.")
    counts = store.load_bundle(bundle)
    # Verify the advance package signature + centre binding now, while still connected.
    from app.services.integrity import canonical_json_bytes
    from app.services.manifest import verify_manifest_signature
    from cryptography.hazmat.primitives import serialization as ser

    c_dir = store.vault_dir / bundle["centre"]["code"]
    checked = []
    for f in c_dir.glob("sms_advance_package_ex*_v*.json"):
        wrapper = json.loads(f.read_text(encoding="utf-8"))
        env = wrapper["envelope"]
        pub = ser.load_pem_public_key(env["manifest_public_key_pem"].encode())
        ok = verify_manifest_signature(env["manifest"], env["manifest_signature_b64"], pub)
        bound = int(env["manifest"]["centre_id"]) == int(bundle["centre"]["id"])
        h_ok = hashlib.sha256(canonical_json_bytes(env)).hexdigest() == wrapper["package_hash"]
        checked.append({"file": f.name, "signature_ok": bool(ok), "centre_bound": bound, "hash_ok": h_ok})
        if not (ok and bound and h_ok):
            raise SystemExit(f"Package verification FAILED for {f.name}: {checked[-1]}")
    store.append_record("staff_action", None, {"action": "offline_provisioned", "by": admin,
                                                 "bundle_sha256": d["bundle_sha256"]})
    return {"provisioned": True, "centre": bundle["centre"], "exam": bundle["exam"], **counts,
            "packages_verified": checked}


def cmd_unlock(args) -> int:
    from app.services.sms_capsule import unlock_centre_package_with_capsule_locally

    store = _store(args)
    centre = json.loads(store.get("centre") or "{}")
    if not centre:
        raise SystemExit("Node is not provisioned.")
    capsule = args.capsule or "\n".join(args.sms_segment or [])
    if not capsule:
        capsule = input("Paste release capsule (base64url or SMS segments): ").strip()
    admin = _staff_check(store, "CENTRE_ADMIN", "Centre admin")
    invig = _staff_check(store, "INVIGILATOR", "Invigilator")
    try:
        res = unlock_centre_package_with_capsule_locally(
            centre_code=centre["code"], capsule_input=capsule, state_dir=store.agent_dir,
            vaults_dir=store.vault_dir, two_person_verified=True,
            device_uid=store.get("device_uid"),
        )
    except Exception as exc:
        store.append_record("staff_action", None, {"action": "capsule_unlock_rejected", "error": str(exc)[:300],
                                                    "admin": admin["username"], "invigilator": invig["username"]})
        print(f"UNLOCK REJECTED: {exc}", file=sys.stderr)
        return 1
    store.append_record("staff_action", None, {
        "action": "capsule_unlocked", "admin": admin["username"], "invigilator": invig["username"],
        "exam_id": res["exam_id"], "paper_id": res["paper_id"], "epoch": res["epoch"],
        "capsule_byte_length": res["capsule_byte_length"]})
    res.pop("unlocked_path", None)
    print(json.dumps(res, indent=2))
    return 0


def cmd_control(args) -> int:
    store = _store(args)
    transitions = {"open": (("locked",), "live"), "pause": (("live",), "paused"),
                   "resume": (("paused",), "live"), "end": (("live", "paused"), "completed")}
    cur = store.get("exam_status", "locked")
    allowed, new = transitions[args.action]
    if cur not in allowed:
        raise SystemExit(f"Cannot {args.action} while session is {cur}.")
    invig = _staff_check(store, "INVIGILATOR", "Invigilator")
    store.set("exam_status", new)
    store.append_record("staff_action", None, {"action": f"session_{args.action}", "by": invig["username"],
                                                "from": cur, "to": new})
    print(f"Session {cur} -> {new}")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from app.centre_node.exam_server import create_app

    store = _store(args)
    if not store.get("centre"):
        raise SystemExit("Node is not provisioned; run `provision` first.")
    print(f"Offline centre node serving on http://{args.host}:{args.port}/api (state: {store.state_dir})")
    uvicorn.run(create_app(store), host=args.host, port=args.port, log_level="info")
    return 0


def cmd_status(args) -> int:
    store = _store(args)
    ok, err = store.verify_chain()
    print(json.dumps({
        "centre": json.loads(store.get("centre") or "null"), "exam": json.loads(store.get("exam") or "null"),
        "device_uid": store.get("device_uid"), "provisioned_at": store.get("provisioned_at"),
        "exam_status": store.get("exam_status"),
        "paper_unlocked": any((store.vault_dir).glob("*/unlocked_ex*_v*.json")),
        "records": store.record_counts(), "record_chain_ok": ok, "record_chain_error": err,
        "last_sync_at": store.get("last_sync_at"),
        "assignments": [{"assignment_id": a["assignment_id"], "status": a["submission_status"],
                         "answered": len(a["responses"])} for a in store.list_assignments()],
    }, indent=2))
    return 0


def cmd_sync(args) -> int:
    store = _store(args)
    try:
        out = sync_node(store, args.server, device_code=args.device_code)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0 if out["exam_records"]["rejected"] == 0 else 2


def sync_node(store, server: str, *, device_code: str = "OFFLINE-NODE", client=None,
              include_sentinel: bool = True) -> dict:
    from datetime import datetime, timezone

    ok, err = store.verify_chain()
    if not ok:
        raise RuntimeError(f"Local record chain failed verification: {err}. Not syncing.")
    total = {"accepted": 0, "duplicate": 0, "rejected": 0}
    pending_before = store.record_counts().get("pending", 0)
    while True:
        batch = store.pending_records(200)
        if not batch:
            break
        r = _signed_post(store, server, "/api/sentinel/agent/exam-sync",
                         {"sync_batch_id": f"OFF-{uuid.uuid4().hex[:12].upper()}", "records": batch,
                          "pending_before": pending_before}, client=client)
        if r.status_code != 200:
            raise RuntimeError(f"Sync failed ({r.status_code}): {r.text}")
        d = r.json()
        store.mark_synced(d["results"])
        total["accepted"] += d["accepted_count"]
        total["duplicate"] += d["duplicate_count"]
        total["rejected"] += d["rejected_count"]
        if d["accepted_count"] + d["duplicate_count"] == 0:
            break
    # Also push the Sentinel buffer (signed operational_unlock events etc.) through the existing pipeline.
    sentinel = None
    centre = json.loads(store.get("centre") or "{}")
    try:
        if not include_sentinel:
            raise LookupError("skipped")
        from app.sentinel_agent.monitor import SentinelAgentService

        agent = SentinelAgentService(server_url=server, centre_id=int(centre.get("id", 0)),
                                     device_uid=store.get("device_uid") or "", device_code=device_code,
                                     watch_paths=[], state_dir=store.agent_dir)
        agent.send_heartbeat()  # marks the node as reconnected (live) on the central monitor
        sentinel = agent.sync_pending_events()
        agent.close()
    except LookupError:
        sentinel = {"status": "skipped"}
    except Exception as exc:  # report, do not hide
        sentinel = {"status": "error", "error": str(exc)}
    store.set("last_sync_at", datetime.now(timezone.utc).isoformat())
    return {"exam_records": total, "remaining": store.record_counts(), "sentinel_events": sentinel}


def cmd_relay(args) -> int:
    import uvicorn

    from app.centre_node.relay import create_relay_app

    ident = input("Centre admin username (authenticates this centre): ").strip()
    pwd = getpass.getpass("Centre admin password: ")
    r = httpx.post(f"{args.upstream.rstrip('/')}/api/auth/login", json={"identifier": ident, "password": pwd},
                   timeout=15)
    if r.status_code != 200 or r.json().get("role_code") != "CENTRE_ADMIN":
        raise SystemExit(f"Centre authentication failed ({r.status_code}).")
    user = r.json()["user"]
    tok = r.json()["access_token"]
    httpx.post(f"{args.upstream.rstrip('/')}/api/auth/logout", headers={"Authorization": f"Bearer {tok}"},
               timeout=10)
    centre = {"id": user.get("centre_id"), "code": user.get("centre_code"), "name": user.get("centre_name")}
    print(f"Online centre {centre['code']} relaying students to {args.upstream} on http://{args.host}:{args.port}/api")
    uvicorn.run(create_relay_app(args.upstream, centre), host=args.host, port=args.port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.centre_node", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--state-dir", default=DEFAULT_STATE)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    pr = sub.add_parser("provision")
    pr.add_argument("--server", required=True)
    pr.add_argument("--exam-id", type=int, required=True)
    pr.add_argument("--device-uid", required=True)
    un = sub.add_parser("unlock")
    un.add_argument("--capsule")
    un.add_argument("--sms-segment", action="append")
    co = sub.add_parser("control")
    co.add_argument("action", choices=["open", "pause", "resume", "end"])
    se = sub.add_parser("serve")
    se.add_argument("--host", default="0.0.0.0")
    se.add_argument("--port", type=int, default=8200)
    sub.add_parser("status")
    sy = sub.add_parser("sync")
    sy.add_argument("--server", required=True)
    sy.add_argument("--device-code", default="OFFLINE-NODE")
    rl = sub.add_parser("relay")
    rl.add_argument("--upstream", required=True)
    rl.add_argument("--host", default="0.0.0.0")
    rl.add_argument("--port", type=int, default=8100)
    args = p.parse_args(argv)
    return {"init": cmd_init, "provision": cmd_provision, "unlock": cmd_unlock, "control": cmd_control,
            "serve": cmd_serve, "status": cmd_status, "sync": cmd_sync, "relay": cmd_relay}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
