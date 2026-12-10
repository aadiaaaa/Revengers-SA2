from __future__ import annotations

from dataclasses import dataclass
import hmac
from typing import Any

from app.services.merkle_tree import BinaryMerkleTree, compute_leaf_hash, hash_internal_node


@dataclass(frozen=True)
class ProofVerificationResult:
    is_valid: bool
    leaf_hash_valid: bool
    reconstructed_root: str
    expected_root: str
    failure_reason: str | None = None


def build_inclusion_proof(
    *,
    tree: BinaryMerkleTree,
    leaf_index: int,
    assignment_record: dict[str, Any],
    registry_version: int,
) -> dict[str, Any]:
    """Generate a self-contained Merkle inclusion proof for a single centre assignment."""
    leaf_hash = compute_leaf_hash(assignment_record)
    if leaf_hash != tree.leaf_hashes[leaf_index]:
        raise ValueError("Assignment record hash does not match tree leaf at leaf_index.")

    return {
        "assignment_record": assignment_record,
        "leaf_hash": leaf_hash,
        "leaf_index": leaf_index,
        "siblings": tree.get_proof_steps(leaf_index),
        "registry_version": registry_version,
        "merkle_root": tree.root,
    }


def verify_inclusion_proof(
    *,
    assignment_record: dict[str, Any],
    leaf_hash: str,
    siblings: list[dict[str, str]],
    trusted_merkle_root: str,
) -> ProofVerificationResult:
    """
    Verify an inclusion proof against a trusted Merkle root commitment.
    Rejects altered records, mismatched leaf hashes, invalid sibling positions,
    tampered sibling hashes, or mismatched roots.
    """
    try:
        computed_leaf = compute_leaf_hash(assignment_record)
    except Exception as exc:
        return ProofVerificationResult(
            is_valid=False,
            leaf_hash_valid=False,
            reconstructed_root="",
            expected_root=trusted_merkle_root,
            failure_reason=f"Invalid canonical assignment record: {exc}",
        )

    if not hmac.compare_digest(computed_leaf.lower(), leaf_hash.lower()):
        return ProofVerificationResult(
            is_valid=False,
            leaf_hash_valid=False,
            reconstructed_root="",
            expected_root=trusted_merkle_root,
            failure_reason="Canonical assignment record does not match claimed leaf_hash.",
        )

    current = computed_leaf.lower()
    try:
        for step in siblings:
            pos = step.get("position")
            sib_hash = str(step.get("hash", "")).lower()
            if pos == "left":
                current = hash_internal_node(sib_hash, current)
            elif pos == "right":
                current = hash_internal_node(current, sib_hash)
            else:
                return ProofVerificationResult(
                    is_valid=False,
                    leaf_hash_valid=True,
                    reconstructed_root="",
                    expected_root=trusted_merkle_root,
                    failure_reason=f"Invalid proof sibling position '{pos}'.",
                )
    except Exception as exc:
        return ProofVerificationResult(
            is_valid=False,
            leaf_hash_valid=True,
            reconstructed_root="",
            expected_root=trusted_merkle_root,
            failure_reason=f"Invalid sibling hash in proof: {exc}",
        )

    root_matches = hmac.compare_digest(current.lower(), trusted_merkle_root.lower())
    return ProofVerificationResult(
        is_valid=root_matches,
        leaf_hash_valid=True,
        reconstructed_root=current,
        expected_root=trusted_merkle_root.lower(),
        failure_reason=None if root_matches else "Reconstructed Merkle root does not match trusted commitment root.",
    )
