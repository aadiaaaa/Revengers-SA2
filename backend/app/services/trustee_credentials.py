"""Development-only trustee credential file store under backend/secrets/.

Never used in production mode (GHOST_PAPER_ENV=production): production tokens
must only exist server-side as SHA-256 hashes (`trustees.api_token_hash`) and be
delivered via one-time ephemeral provisioning.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import _restrict_file_permissions, settings

CREDENTIALS_FILENAME = "trustee_credentials.txt"

DEFAULT_TRUSTEE_DESIGNATIONS: dict[str, str] = {
    "TR-01": "Dr. Arvind Kulkarni — Chief Examination Controller",
    "TR-02": "Ms. Nandini Iyer — Chief Cryptographic Custodian",
    "TR-03": "Prof. Rajeshwar Nair — Academic Senate Chair",
    "TR-04": "Justice (Ret.) Meera Deshmukh — Independent Judicial Observer",
    "TR-05": "Mr. Vikramaditya Rao — Regional Operations Director",
}


class TrusteeCredentialFileError(Exception):
    """Raised on invalid credential storage operations or production misuse."""


class CredentialAlreadyExistsError(TrusteeCredentialFileError):
    """Raised when attempting to overwrite an existing credential without confirmation."""


@dataclass
class TrusteeCredentialRecord:
    trustee_id: str
    designation: str
    access_token: str
    generated_at: str
    status: str  # "Active" or "Revoked"


def get_credentials_file_path(secrets_dir: str | Path | None = None) -> Path:
    root = Path(secrets_dir or settings.trustee_secrets_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    _restrict_file_permissions(root)
    return root / CREDENTIALS_FILENAME


def _canonical_designation(trustee_id: str, designation: str | None = None) -> str:
    if designation and designation.strip():
        return designation.strip()
    return DEFAULT_TRUSTEE_DESIGNATIONS.get(trustee_id, f"{trustee_id} — Examination Release Trustee")


def _normalize_status(status: str | None) -> str:
    if status and status.strip().lower() == "revoked":
        return "Revoked"
    return "Active"


def parse_trustee_credentials_file(
    secrets_dir: str | Path | None = None,
) -> dict[str, TrusteeCredentialRecord]:
    """Read and parse all saved trustee credential records from trustee_credentials.txt."""
    path = Path(secrets_dir or settings.trustee_secrets_dir).resolve() / CREDENTIALS_FILENAME
    if not path.exists():
        return {}

    records: dict[str, TrusteeCredentialRecord] = {}
    current: dict[str, str] = {}

    def _flush() -> None:
        tid = current.get("Trustee ID", "").strip().upper()
        if not tid:
            return
        records[tid] = TrusteeCredentialRecord(
            trustee_id=tid,
            designation=current.get("Trustee Designation", _canonical_designation(tid)).strip(),
            access_token=current.get("Generated Access Token", "").strip(),
            generated_at=current.get("Credential Generated At", "").strip(),
            status=_normalize_status(current.get("Credential Status", "Active")),
        )

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[TRUSTEE ") and line.endswith("]"):
            _flush()
            current = {}
            continue
        if line.startswith("---"):
            _flush()
            current = {}
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            current[key.strip()] = val.strip()

    _flush()
    return records


def _write_credentials_file(
    path: Path,
    records: dict[str, TrusteeCredentialRecord],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict_file_permissions(path.parent)

    ordered_ids = sorted(records.keys())
    lines = [
        "# GHOST PAPER 2.0 — LOCAL DEVELOPMENT TRUSTEE CREDENTIALS",
        "# WARNING: Development-only file. Never commit to Git or use in production.",
        f"# Last Updated (UTC): {datetime.now(timezone.utc).isoformat()}",
        "",
    ]
    for tid in ordered_ids:
        rec = records[tid]
        lines.extend(
            [
                f"[TRUSTEE {rec.trustee_id}]",
                f"Trustee ID: {rec.trustee_id}",
                f"Trustee Designation: {rec.designation}",
                f"Generated Access Token: {rec.access_token}",
                f"Credential Generated At: {rec.generated_at}",
                f"Credential Status: {rec.status}",
                "---",
            ]
        )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _restrict_file_permissions(path)


def save_trustee_credential(
    *,
    trustee_id: str,
    access_token: str,
    designation: str | None = None,
    status: str = "Active",
    secrets_dir: str | Path | None = None,
    overwrite: bool = False,
) -> tuple[TrusteeCredentialRecord, Path, bool]:
    """
    Persist a trustee's development credential into backend/secrets/trustee_credentials.txt.

    Returns (record, file_path, created_or_updated).
    Raises CredentialAlreadyExistsError if a different credential already exists and overwrite=False.
    """
    if settings.is_production:
        raise TrusteeCredentialFileError(
            "Plaintext credential files are forbidden in production mode (GHOST_PAPER_ENV=production)."
        )

    code = trustee_id.strip().upper()
    path = get_credentials_file_path(secrets_dir)
    records = parse_trustee_credentials_file(secrets_dir)
    normalized_status = _normalize_status(status)
    resolved_designation = _canonical_designation(code, designation)

    existing = records.get(code)
    if existing is not None:
        if existing.access_token == access_token:
            # Update metadata/status without altering timestamp if token is unchanged
            changed = (
                existing.status != normalized_status
                or existing.designation != resolved_designation
            )
            if changed:
                existing.status = normalized_status
                existing.designation = resolved_designation
                _write_credentials_file(path, records)
            else:
                _restrict_file_permissions(path)
            return existing, path, changed

        if not overwrite:
            raise CredentialAlreadyExistsError(
                f"Existing {existing.status} credential already recorded for {code} "
                f"(generated at {existing.generated_at}). Use --regenerate to replace it."
            )

    new_record = TrusteeCredentialRecord(
        trustee_id=code,
        designation=resolved_designation,
        access_token=access_token,
        generated_at=datetime.now(timezone.utc).isoformat(),
        status=normalized_status,
    )
    records[code] = new_record
    _write_credentials_file(path, records)
    return new_record, path, True


def update_trustee_credential_status(
    trustee_id: str,
    status: str,
    *,
    secrets_dir: str | Path | None = None,
) -> Path | None:
    """Update Active/Revoked status in trustee_credentials.txt if a record exists."""
    if settings.is_production:
        return None
    code = trustee_id.strip().upper()
    records = parse_trustee_credentials_file(secrets_dir)
    rec = records.get(code)
    if rec is None:
        return None
    rec.status = _normalize_status(status)
    path = get_credentials_file_path(secrets_dir)
    _write_credentials_file(path, records)
    return path
