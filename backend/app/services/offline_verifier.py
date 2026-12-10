"""
Standalone Zero-Network Offline Forensic Bundle Verifier (Stage 8).

Runs solely on Python standard library + `cryptography` with zero database, server, or internet access.
Usage:
    python -m app.services.offline_verifier /path/to/case-forensic-bundle.zip
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import sys
from typing import Any
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

BUNDLE_DOMAIN_TAG = b"GHOST-FORENSIC-BUNDLE-V1"
CUSTODY_DOMAIN_TAG = b"GHOST-CUSTODY-V1"
NODE_DOMAIN_PREFIX = b"GHOST-MERKLE-NODE-V1\x00"


def _canonical_json_bytes(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_merkle_steps(leaf_hash: str, steps: list[dict[str, str]], expected_root: str) -> bool:
    cur = bytes.fromhex(leaf_hash)
    for st in steps:
        sib = bytes.fromhex(st["hash"])
        if st.get("position") == "left":
            cur = hashlib.sha256(NODE_DOMAIN_PREFIX + sib + cur).digest()
        elif st.get("position") == "right":
            cur = hashlib.sha256(NODE_DOMAIN_PREFIX + cur + sib).digest()
        else:
            return False
    return cur.hex().lower() == expected_root.lower()


def verify_offline_forensic_bundle_bytes(zip_bytes: bytes) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, Any] = {}

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except Exception as exc:
        return {"valid": False, "errors": [f"Invalid ZIP archive: {exc}"], "checks": {}}

    with zf:
        names = set(zf.namelist())
        required = {
            "bundle_manifest.json",
            "SHA256SUMS",
            "case.json",
            "evidence.json",
            "custody_chain.json",
            "merkle_proofs.json",
            "public_keys.json",
        }
        missing = sorted(required - names)
        if missing:
            return {"valid": False, "errors": [f"Missing required bundle files: {missing}"], "checks": {}}

        manifest = json.loads(zf.read("bundle_manifest.json").decode("utf-8"))
        pub_keys = json.loads(zf.read("public_keys.json").decode("utf-8"))
        sha_lines = [ln.strip() for ln in zf.read("SHA256SUMS").decode("utf-8").splitlines() if ln.strip()]

        # 1. Verify SHA-256 of every archive file against bundle_manifest.file_hashes & SHA256SUMS
        file_hashes: dict[str, str] = manifest.get("file_hashes", {})
        hashes_ok = True
        for fname, expected_hex in file_hashes.items():
            if fname not in names:
                errors.append(f"Listed manifest file missing in zip: {fname}")
                hashes_ok = False
                continue
            actual_hex = _sha256_bytes(zf.read(fname))
            if actual_hex.lower() != str(expected_hex).lower():
                errors.append(f"SHA-256 mismatch on {fname} (expected={expected_hex[:12]}.. got={actual_hex[:12]}..)")
                hashes_ok = False

        sums_map: dict[str, str] = {}
        for ln in sha_lines:
            parts = ln.split()
            if len(parts) >= 2:
                sums_map[parts[1]] = parts[0]
        for fname, expected_hex in file_hashes.items():
            if sums_map.get(fname, "").lower() != str(expected_hex).lower():
                errors.append(f"SHA256SUMS mismatch on {fname}")
                hashes_ok = False
        checks["file_hashes_ok"] = hashes_ok

        # 2. Verify Ed25519 signature over bundle_manifest signing header
        manifest_sig_ok = False
        try:
            pub_pem = pub_keys["manifest_public_key_pem"]
            pub_obj = serialization.load_pem_public_key(pub_pem.encode("utf-8"))
            if isinstance(pub_obj, Ed25519PublicKey):
                signed_header = {
                    "bundle_format": manifest["bundle_format"],
                    "case_code": manifest["case_code"],
                    "exported_at": manifest["exported_at"],
                    "file_hashes": manifest["file_hashes"],
                }
                raw_msg = BUNDLE_DOMAIN_TAG + _canonical_json_bytes(signed_header)
                pub_obj.verify(base64.b64decode(manifest["manifest_signature_b64"]), raw_msg)
                manifest_sig_ok = True
        except Exception as exc:
            errors.append(f"Bundle manifest Ed25519 signature invalid: {exc}")
        checks["manifest_signature_ok"] = manifest_sig_ok

        # 3. Verify evidence & custody chain hash linkage + Ed25519 custody signatures
        try:
            ev_rows = json.loads(zf.read("evidence.json").decode("utf-8"))
            cust_rows = json.loads(zf.read("custody_chain.json").decode("utf-8"))
            proof_rows = json.loads(zf.read("merkle_proofs.json").decode("utf-8"))
        except Exception as exc:
            errors.append(f"Corrupted JSON payload in archive: {exc}")
            checks["custody_chain_ok"] = False
            checks["merkle_proofs_ok"] = False
            return {
                "valid": False,
                "case_code": manifest.get("case_code"),
                "errors": errors,
                "checks": checks,
            }

        custody_by_ev: dict[int, list[dict[str, Any]]] = {}
        for ce in cust_rows:
            custody_by_ev.setdefault(int(ce["evidence_id"]), []).append(ce)

        pub_map: dict[str, Ed25519PublicKey] = {}
        for kid, pem_str in (pub_keys.get("known_signing_keys") or {}).items():
            obj = serialization.load_pem_public_key(pem_str.encode("utf-8"))
            if isinstance(obj, Ed25519PublicKey):
                pub_map[kid] = obj
        if "manifest_public_key_pem" in pub_keys:
            m_obj = serialization.load_pem_public_key(pub_keys["manifest_public_key_pem"].encode("utf-8"))
            if isinstance(m_obj, Ed25519PublicKey):
                pub_map.setdefault("default", m_obj)

        custody_ok = True
        for ev in ev_rows:
            events = sorted(custody_by_ev.get(int(ev["id"]), []), key=lambda x: int(x["sequence_number"]))
            prev_h = "0" * 64
            expected_seq = 1
            for ce in events:
                if int(ce["sequence_number"]) != expected_seq:
                    errors.append(f"Custody sequence gap on evidence {ev['evidence_code']}: seq={ce['sequence_number']}")
                    custody_ok = False
                if str(ce["previous_custody_hash"]).lower() != prev_h.lower():
                    errors.append(f"Custody hash chain break on evidence {ev['evidence_code']} seq={ce['sequence_number']}")
                    custody_ok = False
                sig_b64 = ce.get("signature_b64")
                if sig_b64:
                    pub = pub_map.get(str(ce.get("signing_key_id") or "default")) or pub_map.get("default")
                    if pub is None:
                        errors.append(f"Missing public key for custody event seq={ce['sequence_number']}")
                        custody_ok = False
                    else:
                        try:
                            pub.verify(
                                base64.b64decode(sig_b64),
                                CUSTODY_DOMAIN_TAG + str(ce["current_custody_hash"]).encode("ascii"),
                            )
                        except InvalidSignature:
                            errors.append(f"Custody Ed25519 signature invalid on {ev['evidence_code']} seq={ce['sequence_number']}")
                            custody_ok = False
                prev_h = str(ce["current_custody_hash"])
                expected_seq += 1
        checks["custody_chain_ok"] = custody_ok

        # 4. Verify embedded Merkle inclusion proofs
        merkle_ok = True
        for pr in proof_rows:
            if not verify_merkle_steps(pr["leaf_hash"], pr["steps"], pr["merkle_root"]):
                errors.append(f"Merkle inclusion proof failed for leaf {pr['leaf_hash'][:12]}..")
                merkle_ok = False
        checks["merkle_proofs_ok"] = merkle_ok
        checks["verified_proof_count"] = len(proof_rows)
        checks["evidence_count"] = len(ev_rows)
        checks["custody_event_count"] = len(cust_rows)

    return {
        "valid": len(errors) == 0 and manifest_sig_ok and hashes_ok and custody_ok and merkle_ok,
        "case_code": manifest.get("case_code"),
        "errors": errors,
        "checks": checks,
    }


def verify_offline_forensic_bundle_path(path: str) -> dict[str, Any]:
    with open(path, "rb") as fh:
        return verify_offline_forensic_bundle_bytes(fh.read())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a Ghost Paper 2.0 offline forensic bundle ZIP.")
    parser.add_argument("bundle_zip", help="Path to exported forensic bundle .zip")
    args = parser.parse_args(argv)
    res = verify_offline_forensic_bundle_path(args.bundle_zip)
    print(json.dumps(res, indent=2))
    return 0 if res["valid"] else 2


if __name__ == "__main__":
    sys.exit(main())
