from __future__ import annotations

import hashlib
import json
from typing import Any

LEAF_DOMAIN_PREFIX = b"GHOST-ASSIGNMENT-V1\x00"
NODE_DOMAIN_PREFIX = b"GHOST-MERKLE-NODE-V1\x00"


def build_canonical_assignment_record(
    *,
    exam_id: int,
    centre_id: int,
    paper_id: int,
    package_id: int,
    package_version: int,
    question_set_hash: str,
    encrypted_package_hash: str,
    registry_version: int,
) -> dict[str, Any]:
    """
    Construct the canonical assignment record with deterministic key set and types.
    """
    return {
        "exam_id": int(exam_id),
        "centre_id": int(centre_id),
        "paper_id": int(paper_id),
        "package_id": int(package_id),
        "package_version": int(package_version),
        "question_set_hash": str(question_set_hash).lower(),
        "encrypted_package_hash": str(encrypted_package_hash).lower(),
        "registry_version": int(registry_version),
    }


def canonical_assignment_bytes(record: dict[str, Any]) -> bytes:
    """Deterministic UTF-8 JSON encoding for assignment records."""
    ordered = build_canonical_assignment_record(
        exam_id=record["exam_id"],
        centre_id=record["centre_id"],
        paper_id=record["paper_id"],
        package_id=record["package_id"],
        package_version=record["package_version"],
        question_set_hash=record["question_set_hash"],
        encrypted_package_hash=record["encrypted_package_hash"],
        registry_version=record["registry_version"],
    )
    return json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_leaf_hash(record: dict[str, Any]) -> str:
    """Compute domain-separated SHA-256 leaf hash: SHA256('GHOST-ASSIGNMENT-V1\\x00' || canonical_record)."""
    return hashlib.sha256(LEAF_DOMAIN_PREFIX + canonical_assignment_bytes(record)).hexdigest()


def hash_internal_node(left_hex: str, right_hex: str) -> str:
    """
    Combine two 32-byte child digests using domain separation:
    SHA256('GHOST-MERKLE-NODE-V1\\x00' || left_bytes || right_bytes).
    """
    left_bytes = bytes.fromhex(left_hex)
    right_bytes = bytes.fromhex(right_hex)
    if len(left_bytes) != 32 or len(right_bytes) != 32:
        raise ValueError("Merkle child hashes must be 32-byte SHA-256 digests.")
    return hashlib.sha256(NODE_DOMAIN_PREFIX + left_bytes + right_bytes).hexdigest()


def sort_assignment_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Sort assignment records deterministically before tree construction so database
    row order never alters the resulting Merkle root.
    """
    return sorted(
        records,
        key=lambda r: (int(r["centre_id"]), int(r["paper_id"]), int(r["package_id"])),
    )


class BinaryMerkleTree:
    """
    Deterministic binary SHA-256 Merkle tree using explicit domain separation and
    odd-node promotion: when a level has an odd number of nodes, the trailing unpaired
    node is promoted unchanged to the next level without duplicating itself.
    """

    def __init__(self, leaf_hashes: list[str]) -> None:
        if not leaf_hashes:
            raise ValueError("Merkle tree requires at least 1 leaf.")
        for h in leaf_hashes:
            raw = bytes.fromhex(h)
            if len(raw) != 32:
                raise ValueError("Each Merkle leaf hash must be a 64-char hex SHA-256 digest.")

        self.leaf_hashes: list[str] = [h.lower() for h in leaf_hashes]
        self.levels: list[list[str]] = [self.leaf_hashes]

        current = self.leaf_hashes
        while len(current) > 1:
            next_level: list[str] = []
            for i in range(0, len(current), 2):
                if i + 1 < len(current):
                    next_level.append(hash_internal_node(current[i], current[i + 1]))
                else:
                    # Odd-node rule: promote trailing unpaired node unchanged to next level
                    next_level.append(current[i])
            self.levels.append(next_level)
            current = next_level

        self.root: str = current[0]

    @classmethod
    def from_records(cls, records: list[dict[str, Any]]) -> tuple["BinaryMerkleTree", list[dict[str, Any]]]:
        sorted_records = sort_assignment_records(records)
        leaf_hashes = [compute_leaf_hash(r) for r in sorted_records]
        return cls(leaf_hashes), sorted_records

    def get_proof_steps(self, leaf_index: int) -> list[dict[str, str]]:
        """
        Return sibling steps from leaf_index to root:
        `[{"position": "left" | "right", "hash": "<hex>"}, ...]`.
        """
        if leaf_index < 0 or leaf_index >= len(self.leaf_hashes):
            raise IndexError(f"leaf_index {leaf_index} out of range [0, {len(self.leaf_hashes)}).")

        steps: list[dict[str, str]] = []
        idx = leaf_index
        for level in self.levels[:-1]:
            if idx % 2 == 0:
                sibling_idx = idx + 1
                if sibling_idx < len(level):
                    steps.append({"position": "right", "hash": level[sibling_idx]})
            else:
                sibling_idx = idx - 1
                steps.append({"position": "left", "hash": level[sibling_idx]})
            idx //= 2
        return steps
