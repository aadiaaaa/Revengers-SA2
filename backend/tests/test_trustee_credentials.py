from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from app.config import settings
from app.database import get_session_factory
from app.models import Trustee
from app.services.integrity import sha256_hex
from app.services.trustee_credentials import (
    CredentialAlreadyExistsError,
    get_credentials_file_path,
    parse_trustee_credentials_file,
    save_trustee_credential,
    update_trustee_credential_status,
)
from app.services.trustee_service import (
    DEFAULT_TRUSTEES,
    ReleaseAuthorizationError,
    ensure_trustee_auth_tokens,
    issue_production_one_time_trustee_credential,
    load_or_create_dev_trustee_token,
    regenerate_dev_trustee_token,
    revoke_trustee,
)
from sqlalchemy import select


def test_save_all_five_trustees_and_prevent_accidental_overwrite(tmp_path: Path) -> None:
    keys_dir = tmp_path / "keys"
    secrets_dir = tmp_path / "secrets"

    generated: dict[str, str] = {}
    for code, name, role, _ in DEFAULT_TRUSTEES:
        tok = load_or_create_dev_trustee_token(
            code,
            keys_dir=keys_dir,
            secrets_dir=secrets_dir,
            designation=f"{name} — {role}",
            status="Active",
        )
        generated[code] = tok

    creds_path = get_credentials_file_path(secrets_dir)
    assert creds_path.exists()
    text = creds_path.read_text(encoding="utf-8")

    # Verify all 5 trustees and all 5 required fields exist in the same file
    records = parse_trustee_credentials_file(secrets_dir)
    assert sorted(records.keys()) == ["TR-01", "TR-02", "TR-03", "TR-04", "TR-05"]
    for code, name, role, _ in DEFAULT_TRUSTEES:
        rec = records[code]
        assert rec.trustee_id == code
        assert name in rec.designation
        assert role in rec.designation
        assert rec.access_token == generated[code]
        assert rec.generated_at
        assert rec.status == "Active"
        assert generated[code] in text

    # Re-running load_or_create does not overwrite existing credentials
    tok_again = load_or_create_dev_trustee_token(
        "TR-01",
        keys_dir=keys_dir,
        secrets_dir=secrets_dir,
    )
    assert tok_again == generated["TR-01"]

    # Trying to overwrite a different credential without confirmation raises error
    with pytest.raises(CredentialAlreadyExistsError):
        save_trustee_credential(
            trustee_id="TR-01",
            access_token="different-token-value-1234567890",
            secrets_dir=secrets_dir,
            overwrite=False,
        )

    with pytest.raises(CredentialAlreadyExistsError):
        regenerate_dev_trustee_token(
            "TR-01",
            keys_dir=keys_dir,
            secrets_dir=secrets_dir,
            confirm_overwrite=False,
        )

    # Confirmed regeneration replaces ONLY TR-01 and preserves TR-02..TR-05
    new_tok, out_path = regenerate_dev_trustee_token(
        "TR-01",
        keys_dir=keys_dir,
        secrets_dir=secrets_dir,
        confirm_overwrite=True,
    )
    assert out_path == creds_path
    assert new_tok != generated["TR-01"]

    updated = parse_trustee_credentials_file(secrets_dir)
    assert updated["TR-01"].access_token == new_tok
    for untouched in ["TR-02", "TR-03", "TR-04", "TR-05"]:
        assert updated[untouched].access_token == generated[untouched]


def test_cli_generates_saves_warns_and_refuses_production(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    keys_dir = tmp_path / "cli_keys"
    secrets_dir = tmp_path / "cli_secrets"

    env = os.environ.copy()
    env["GHOST_PAPER_ENV"] = "development"
    env["TRUSTEE_KEYS_DIR"] = str(keys_dir)
    env["TRUSTEE_SECRETS_DIR"] = str(secrets_dir)

    # 1. Single trustee CLI output & file verification
    res1 = subprocess.run(
        [sys.executable, "-m", "app.dev_token", "--trustee", "TR-01"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res1.returncode == 0, res1.stderr
    assert "TR-01" in res1.stdout
    assert "Saved to Credentials Store: YES" in res1.stdout
    assert "trustee_credentials.txt" in res1.stdout

    # 2. All 5 trustees CLI output
    res_all = subprocess.run(
        [sys.executable, "-m", "app.dev_token", "--all-trustees"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_all.returncode == 0, res_all.stderr
    records = parse_trustee_credentials_file(secrets_dir)
    assert sorted(records.keys()) == ["TR-01", "TR-02", "TR-03", "TR-04", "TR-05"]
    first_tr1 = records["TR-01"].access_token

    # 3. Attempting --regenerate without confirmation aborts and preserves existing token
    res_abort = subprocess.run(
        [sys.executable, "-m", "app.dev_token", "--trustee", "TR-01", "--regenerate"],
        cwd=str(backend_dir),
        env=env,
        input="",
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_abort.returncode != 0
    assert "[WARNING]" in res_abort.stdout
    assert parse_trustee_credentials_file(secrets_dir)["TR-01"].access_token == first_tr1

    # 4. --regenerate --yes warns and replaces cleanly
    res_regen = subprocess.run(
        [sys.executable, "-m", "app.dev_token", "--trustee", "TR-01", "--regenerate", "--yes"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_regen.returncode == 0, res_regen.stderr
    assert "Regenerated credential" in res_regen.stdout
    assert parse_trustee_credentials_file(secrets_dir)["TR-01"].access_token != first_tr1

    # 5. Production mode refuses plaintext file creation/CLI export
    prod_env = env.copy()
    prod_env["GHOST_PAPER_ENV"] = "production"
    res_prod = subprocess.run(
        [sys.executable, "-m", "app.dev_token", "--trustee", "TR-01"],
        cwd=str(backend_dir),
        env=prod_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_prod.returncode != 0
    assert "production" in res_prod.stderr.lower()


def test_revoke_syncs_status_and_production_one_time_delivery_hashes_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    admin_headers = {"Authorization": f"Bearer {settings.resolve_admin_api_token()}"}
    boot = client.post("/api/release/trustees/bootstrap", headers=admin_headers)
    assert boot.status_code == 200, boot.text

    # Generate dev credentials for TR-02 and check Active status
    tr2_tok = load_or_create_dev_trustee_token("TR-02")
    assert parse_trustee_credentials_file()["TR-02"].status == "Active"

    # Authenticates via existing flow
    login_ok = client.post(
        "/api/trustee/auth/login",
        json={"trustee_code": "TR-02", "token": tr2_tok},
    )
    assert login_ok.status_code == 200

    try:
        # Revoking updates credential file status to Revoked and blocks auth
        with get_session_factory()() as db:
            tr2_row = next(t for t in boot.json() if t["code"] == "TR-02")
            revoke_trustee(db, tr2_row["id"])
        assert parse_trustee_credentials_file()["TR-02"].status == "Revoked"

        # Production mode refuses plaintext file write and uses hashed-only one-time delivery
        prod_secrets = tmp_path / "prod_secrets_should_not_exist"
        monkeypatch.setattr(settings, "environment", "production")
        monkeypatch.setattr(settings, "admin_api_token", "prod-admin-secret-token-for-test-only")
        with pytest.raises(ReleaseAuthorizationError):
            load_or_create_dev_trustee_token("TR-01", secrets_dir=prod_secrets)
        with pytest.raises(Exception):
            save_trustee_credential(
                trustee_id="TR-01",
                access_token="should-never-write-in-prod-123456",
                secrets_dir=prod_secrets,
            )
        assert not (prod_secrets / "trustee_credentials.txt").exists()

        with get_session_factory()() as db:
            delivery = issue_production_one_time_trustee_credential(db, "TR-03")
            raw_one_time = delivery["one_time_access_token"]
            assert delivery["storage_policy"] == "hashed_only_server_side_no_plaintext_disk_storage"

            # DB stores SHA-256 hash, never plaintext token
            tr3 = db.scalar(select(Trustee).where(Trustee.code == "TR-03"))
            assert tr3 is not None
            assert tr3.api_token_hash == sha256_hex(raw_one_time.encode("utf-8"))
            assert tr3.api_token_hash != raw_one_time

        # One-time token authenticates cleanly even under production setting
        login_prod = client.post(
            "/api/trustee/auth/login",
            json={"trustee_code": "TR-03", "token": raw_one_time},
        )
        assert login_prod.status_code == 200, login_prod.text
    finally:
        monkeypatch.undo()
        with get_session_factory()() as db:
            tr2_db = db.scalar(select(Trustee).where(Trustee.code == "TR-02"))
            if tr2_db is not None:
                tr2_db.status = "active"
                tr2_db.revoked_at = None
                db.commit()
            ensure_trustee_auth_tokens(db)
        update_trustee_credential_status("TR-02", "Active")


def test_gitignore_excludes_trustee_credentials() -> None:
    repo_root = Path(__file__).resolve().parent.parent.parent
    check_cred = subprocess.run(
        ["git", "check-ignore", "backend/secrets/trustee_credentials.txt"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_cred.returncode == 0
    check_readme = subprocess.run(
        ["git", "check-ignore", "backend/secrets/README.md"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_readme.returncode != 0
