from __future__ import annotations

import hashlib
import random

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import get_session_factory
from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    EncryptedPackage,
    Paper,
)
from app.services.key_manager import get_key_provider
from app.services.merkle_proof import build_inclusion_proof, verify_inclusion_proof
from app.services.merkle_tree import (
    BinaryMerkleTree,
    build_canonical_assignment_record,
    compute_leaf_hash,
)
from app.services.registry_integrity import verify_registry_integrity
from app.services.root_signer import (
    build_root_commitment,
    get_commitment_archive,
    sign_root_commitment,
    verify_root_commitment_signature,
)


def _sample_records(n: int, version: int = 1) -> list[dict]:
    records = []
    for i in range(1, n + 1):
        records.append(
            build_canonical_assignment_record(
                exam_id=1,
                centre_id=i,
                paper_id=1000 + i,
                package_id=2000 + i,
                package_version=1,
                question_set_hash=hashlib.sha256(f"qset-{i}".encode()).hexdigest(),
                encrypted_package_hash=hashlib.sha256(f"pkg-{i}".encode()).hexdigest(),
                registry_version=version,
            )
        )
    return records


# ---------------------------------------------------------------------------
# 1. Pure Merkle Tree, Odd-Node Rule & Proof Security Unit Tests
# ---------------------------------------------------------------------------

def test_deterministic_merkle_root_regardless_of_input_order() -> None:
    records = _sample_records(500)
    shuffled = list(records)
    random.Random(42).shuffle(shuffled)

    tree1, sorted1 = BinaryMerkleTree.from_records(records)
    tree2, sorted2 = BinaryMerkleTree.from_records(shuffled)

    assert sorted1 == sorted2
    assert tree1.root == tree2.root
    assert len(tree1.root) == 64


@pytest.mark.parametrize("leaf_count", [1, 3, 5, 499, 500])
def test_odd_and_even_leaf_counts_inclusion_proofs(leaf_count: int) -> None:
    records = _sample_records(leaf_count)
    tree, sorted_records = BinaryMerkleTree.from_records(records)

    for idx in range(leaf_count):
        proof = build_inclusion_proof(
            tree=tree,
            leaf_index=idx,
            assignment_record=sorted_records[idx],
            registry_version=1,
        )
        res = verify_inclusion_proof(
            assignment_record=proof["assignment_record"],
            leaf_hash=proof["leaf_hash"],
            siblings=proof["siblings"],
            trusted_merkle_root=tree.root,
        )
        assert res.is_valid is True, f"Proof failed for n={leaf_count}, idx={idx}: {res}"


def test_inclusion_proof_rejects_all_tamper_vectors() -> None:
    records = _sample_records(17)
    tree, sorted_records = BinaryMerkleTree.from_records(records)
    proof = build_inclusion_proof(
        tree=tree,
        leaf_index=5,
        assignment_record=sorted_records[5],
        registry_version=1,
    )

    # 1. Changed centre assignment
    bad_centre = dict(proof["assignment_record"], centre_id=999)
    assert (
        verify_inclusion_proof(
            assignment_record=bad_centre,
            leaf_hash=proof["leaf_hash"],
            siblings=proof["siblings"],
            trusted_merkle_root=tree.root,
        ).is_valid
        is False
    )

    # 2. Changed paper_id
    bad_paper = dict(proof["assignment_record"], paper_id=99999)
    assert (
        verify_inclusion_proof(
            assignment_record=bad_paper,
            leaf_hash=compute_leaf_hash(bad_paper),
            siblings=proof["siblings"],
            trusted_merkle_root=tree.root,
        ).is_valid
        is False
    )

    # 3. Changed encrypted_package_hash
    bad_pkg_hash = dict(proof["assignment_record"], encrypted_package_hash="f" * 64)
    assert (
        verify_inclusion_proof(
            assignment_record=bad_pkg_hash,
            leaf_hash=compute_leaf_hash(bad_pkg_hash),
            siblings=proof["siblings"],
            trusted_merkle_root=tree.root,
        ).is_valid
        is False
    )

    # 4. Invalid sibling hash
    bad_siblings = [dict(s) for s in proof["siblings"]]
    bad_siblings[0]["hash"] = "0" * 64
    assert (
        verify_inclusion_proof(
            assignment_record=proof["assignment_record"],
            leaf_hash=proof["leaf_hash"],
            siblings=bad_siblings,
            trusted_merkle_root=tree.root,
        ).is_valid
        is False
    )

    # 5. Flipped left/right proof ordering
    flipped_siblings = [dict(s) for s in proof["siblings"]]
    flipped_siblings[0]["position"] = "left" if flipped_siblings[0]["position"] == "right" else "right"
    assert (
        verify_inclusion_proof(
            assignment_record=proof["assignment_record"],
            leaf_hash=proof["leaf_hash"],
            siblings=flipped_siblings,
            trusted_merkle_root=tree.root,
        ).is_valid
        is False
    )

    # 6. Wrong trusted Merkle root
    assert (
        verify_inclusion_proof(
            assignment_record=proof["assignment_record"],
            leaf_hash=proof["leaf_hash"],
            siblings=proof["siblings"],
            trusted_merkle_root="a" * 64,
        ).is_valid
        is False
    )


def test_root_commitment_signing_and_key_separation() -> None:
    kp = get_key_provider()
    manifest_key_id, _ = kp.get_signing_key()
    reg_key_id, reg_priv = kp.get_registry_signing_key()
    assert reg_key_id != manifest_key_id

    commitment = build_root_commitment(
        exam_id=1,
        registry_id=1,
        registry_version=1,
        merkle_root="b" * 64,
        leaf_count=500,
        signing_key_id=reg_key_id,
    )
    sig = sign_root_commitment(commitment, reg_priv)
    assert verify_root_commitment_signature(commitment, sig, reg_priv.public_key()) is True

    # Tampered commitment fails
    tampered = dict(commitment, merkle_root="c" * 64)
    assert verify_root_commitment_signature(tampered, sig, reg_priv.public_key()) is False

    # Wrong signing key (including manifest key or random Ed25519 key) fails
    other_pub = Ed25519PrivateKey.generate().public_key()
    assert verify_root_commitment_signature(commitment, sig, other_pub) is False
    _, manifest_pub = kp.get_public_verification_key()
    assert verify_root_commitment_signature(commitment, sig, manifest_pub) is False


# ---------------------------------------------------------------------------
# 2. Full 500-Centre PostgreSQL Registry, Auth, Integrity & Versioning Tests
# ---------------------------------------------------------------------------

def _ensure_500_encrypted_packages(client: TestClient) -> tuple[int, int]:
    hdrs = {"X-Admin-Token": settings.resolve_admin_api_token()}
    jobs = client.get("/api/factory/jobs", headers=hdrs).json()
    completed = [j for j in jobs if j["status"] == "completed" and j["generated_papers"] == 500]
    if completed:
        job_id = completed[0]["id"]
        exam_id = completed[0]["exam_id"]
    else:
        client.post("/api/factory/seed-benchmark?reset=true", headers=hdrs)
        exams = client.get("/api/exams", headers=hdrs).json()
        exam_id = exams[0]["id"]
        gen = client.post(
            "/api/factory/generate",
            headers=hdrs,
            json={
                "exam_id": exam_id,
                "seed": 202601,
                "paper_count": 500,
                "run_async": False,
                "auto_integrate": False,
            },
        )
        assert gen.status_code == 201, gen.text
        job_id = gen.json()["id"]

    bulk_enc = client.post(
        "/api/crypto/packages/generate-bulk",
        headers=hdrs,
        json={"job_id": job_id, "force_new_version": False},
    )
    assert bulk_enc.status_code == 200, bulk_enc.text
    assert bulk_enc.json()["total_papers"] == 500
    return exam_id, job_id


def test_500_centre_merkle_registry_commit_and_all_500_proofs(client: TestClient) -> None:
    exam_id, job_id = _ensure_500_encrypted_packages(client)

    # Authentication required on administrative commit
    unauth = client.post("/api/registry", json={"exam_id": exam_id, "job_id": job_id})
    assert unauth.status_code == 401
    wrong_auth = client.post(
        "/api/registry",
        headers={"X-Admin-Token": "wrong-token"},
        json={"exam_id": exam_id, "job_id": job_id},
    )
    assert wrong_auth.status_code == 403
    non_ascii_auth = client.post(
        "/api/registry",
        headers=[(b"x-admin-token", b"bad\xa0token")],
        json={"exam_id": exam_id, "job_id": job_id},
    )
    assert non_ascii_auth.status_code == 403

    # Authorized commit succeeds
    resp = client.post(
        "/api/registry",
        headers={"X-Admin-Token": settings.resolve_admin_api_token()},
        json={"exam_id": exam_id, "job_id": job_id, "initiated_by": "test-custodian"},
    )
    assert resp.status_code == 201, resp.text
    reg = resp.json()
    assert reg["leaf_count"] == 500
    assert reg["registry_version"] == 1
    assert reg["status"] == "committed"
    assert reg["commitment"]["verification_status"] == "verified"

    # Silent overwrite without create_new_version is rejected
    conflict = client.post(
        "/api/registry",
        headers={"X-Admin-Token": settings.resolve_admin_api_token()},
        json={"exam_id": exam_id, "job_id": job_id, "create_new_version": False},
    )
    assert conflict.status_code == 409

    # Exported signed commitment and public key work
    export_resp = client.get(f"/api/registry/{reg['id']}/commitment/export")
    assert export_resp.status_code == 200
    assert export_resp.json()["commitment"]["merkle_root"] == reg["merkle_root"]

    pk_resp = client.get("/api/registry/public-key")
    assert pk_resp.status_code == 200
    assert "BEGIN PUBLIC KEY" in pk_resp.json()["public_key_pem"]

    # Full 3-layer integrity verification passes
    verify_resp = client.post(f"/api/registry/{reg['id']}/verify")
    assert verify_resp.status_code == 200
    vr = verify_resp.json()
    assert vr["is_valid"] is True
    assert vr["commitment_signature_valid"] is True
    assert vr["archive_matches_db"] is True
    assert vr["merkle_tree_reconstructed_valid"] is True
    assert vr["live_assignments_match"] is True
    assert vr["leaf_count"] == 500

    # Verify inclusion proof for ALL 500 centres
    session_factory = get_session_factory()
    with session_factory() as db:
        leaves = db.scalars(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == reg["id"])
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
        ).all()
        assert len(leaves) == 500

    # Test API proof endpoint for first, middle, and last centre + verify every single one in-memory
    for sample_centre_id in (leaves[0].centre_id, leaves[249].centre_id, leaves[499].centre_id):
        p_resp = client.get(f"/api/registry/{reg['id']}/proofs/{sample_centre_id}")
        assert p_resp.status_code == 200
        proof_data = p_resp.json()
        v_resp = client.post(
            "/api/registry/proofs/verify",
            json={
                "registry_id": reg["id"],
                "assignment_record": proof_data["assignment_record"],
                "leaf_hash": proof_data["leaf_hash"],
                "siblings": proof_data["siblings"],
            },
        )
        assert v_resp.status_code == 200
        assert v_resp.json()["is_valid"] is True

    # Verify all 500 leaves via BinaryMerkleTree + verify_inclusion_proof
    tree = BinaryMerkleTree([lf.leaf_hash for lf in leaves])
    assert tree.root == reg["merkle_root"]
    for idx, lf in enumerate(leaves):
        p = build_inclusion_proof(
            tree=tree,
            leaf_index=idx,
            assignment_record=lf.canonical_record,
            registry_version=reg["registry_version"],
        )
        res = verify_inclusion_proof(
            assignment_record=p["assignment_record"],
            leaf_hash=p["leaf_hash"],
            siblings=p["siblings"],
            trusted_merkle_root=reg["merkle_root"],
        )
        assert res.is_valid is True


def test_db_tamper_and_root_replacement_cannot_bypass_archive(client: TestClient) -> None:
    exam_id, _ = _ensure_500_encrypted_packages(client)
    regs = client.get(f"/api/registry?exam_id={exam_id}").json()
    assert len(regs) >= 1
    reg = regs[0]

    session_factory = get_session_factory()
    with session_factory() as db:
        db_reg = db.get(AssignmentRegistry, reg["id"])
        db_comm = db.scalar(
            select(AssignmentRegistryCommitment).where(
                AssignmentRegistryCommitment.registry_id == reg["id"]
            )
        )
        assert db_reg is not None and db_comm is not None
        original_root = db_reg.merkle_root
        original_comm_hash = db_comm.commitment_hash

        # 1. Simulate DB root replacement attack (attacker replaces merkle_root in DB)
        db_reg.merkle_root = "f" * 64
        db_comm.commitment_hash = "e" * 64
        db.commit()

        tamper_report = verify_registry_integrity(db, reg["id"])
        assert tamper_report.is_valid is False
        assert tamper_report.archive_matches_db is False
        assert tamper_report.merkle_tree_reconstructed_valid is True
        assert any("independently archived" in r.lower() for r in tamper_report.failure_reasons)

        # Restore DB root & commitment hash
        db_reg.merkle_root = original_root
        db_comm.commitment_hash = original_comm_hash
        db.commit()

        # 2. Simulate post-commit package hash tampering in encrypted_packages table
        first_leaf = db.scalar(
            select(AssignmentRegistryLeaf)
            .where(AssignmentRegistryLeaf.registry_id == reg["id"])
            .order_by(AssignmentRegistryLeaf.leaf_index.asc())
            .limit(1)
        )
        assert first_leaf is not None
        pkg = db.get(EncryptedPackage, first_leaf.package_id)
        assert pkg is not None
        orig_pkg_hash = pkg.package_hash
        pkg.package_hash = "0" * 64
        db.commit()

        pkg_tamper_report = verify_registry_integrity(db, reg["id"])
        assert pkg_tamper_report.is_valid is False
        assert pkg_tamper_report.live_assignments_match is False
        assert len(pkg_tamper_report.mismatches) >= 1

        # Restore package hash and verify clean pass
        pkg.package_hash = orig_pkg_hash
        db.commit()
        clean_report = verify_registry_integrity(db, reg["id"])
        assert clean_report.is_valid is True


def test_historical_registry_version_preservation_and_correction(client: TestClient) -> None:
    exam_id, job_id = _ensure_500_encrypted_packages(client)
    regs_before = client.get(f"/api/registry?exam_id={exam_id}").json()
    v1 = regs_before[-1]

    # Attempting new version without correction_reason must fail (422)
    no_reason = client.post(
        "/api/registry",
        headers={"X-Admin-Token": settings.resolve_admin_api_token()},
        json={"exam_id": exam_id, "job_id": job_id, "create_new_version": True, "correction_reason": ""},
    )
    assert no_reason.status_code == 422

    # Commit v2 with valid correction_reason
    v2_resp = client.post(
        "/api/registry",
        headers={"X-Admin-Token": settings.resolve_admin_api_token()},
        json={
            "exam_id": exam_id,
            "job_id": job_id,
            "create_new_version": True,
            "correction_reason": "Custodian audit verification re-snapshot",
            "initiated_by": "audit-officer-01",
        },
    )
    assert v2_resp.status_code == 201, v2_resp.text
    v2 = v2_resp.json()
    assert v2["registry_version"] == regs_before[0]["registry_version"] + 1
    assert v2["previous_registry_id"] == regs_before[0]["id"]
    assert v2["status"] == "committed"
    assert v2["correction_reason"] == "Custodian audit verification re-snapshot"
    assert v2["initiated_by"] == "audit-officer-01"

    # Verify v1 remains preserved & superseded without losing its root, leaves, or archived commitment
    regs_after = client.get(f"/api/registry?exam_id={exam_id}").json()
    assert len(regs_after) == len(regs_before) + 1
    v1_after = next(r for r in regs_after if r["id"] == v1["id"])
    assert v1_after["status"] == "superseded"
    assert v1_after["merkle_root"] == v1["merkle_root"]
    assert v1_after["leaf_count"] == 500
    assert v1_after["commitment"]["archive_ref"] == v1["commitment"]["archive_ref"]

    # Archived commitment for v1 is still independently loadable
    arch = get_commitment_archive()
    v1_bundle = arch.load_commitment(v1_after["commitment"]["archive_ref"])
    assert v1_bundle["commitment"]["merkle_root"] == v1["merkle_root"]
