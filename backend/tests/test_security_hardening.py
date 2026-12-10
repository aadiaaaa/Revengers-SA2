from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import (  # noqa: E402
    DEV_ADMIN_TOKEN_FILENAME,
    DEV_MASTER_SECRET_FILENAME,
    Settings,
)
from app.services.key_manager import EnvDevKeyProvider  # noqa: E402


def _generate_ed25519_pem() -> str:
    priv = Ed25519PrivateKey.generate()
    return priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


def test_config_contains_no_hardcoded_secrets(tmp_path: Path) -> None:
    s = Settings(_env_file=None, signing_keys_dir=str(tmp_path / ".keys"))
    assert s.environment == "development"
    assert s.is_production is False
    assert s.ghost_paper_master_secret is None
    assert s.admin_api_token is None
    assert s.ghost_paper_signing_private_key_pem is None
    assert s.ghost_paper_registry_signing_private_key_pem is None
    assert s.ghost_paper_release_authority_private_key_pem is None


def test_dev_secrets_auto_generated_persisted_and_unique_per_environment(tmp_path: Path) -> None:
    dir_a = tmp_path / "env_a" / ".keys"
    dir_b = tmp_path / "env_b" / ".keys"

    s_a1 = Settings(_env_file=None, signing_keys_dir=str(dir_a))
    master_a1 = s_a1.resolve_master_secret()
    token_a1 = s_a1.resolve_admin_api_token()

    assert len(master_a1) == 64
    assert len(token_a1) >= 32
    assert (dir_a / DEV_MASTER_SECRET_FILENAME).exists()
    assert (dir_a / DEV_ADMIN_TOKEN_FILENAME).exists()

    # Simulated restart in same directory reuses persisted secrets identically
    s_a2 = Settings(_env_file=None, signing_keys_dir=str(dir_a))
    assert s_a2.resolve_master_secret() == master_a1
    assert s_a2.resolve_admin_api_token() == token_a1

    # Different fresh clone directory generates completely independent random secrets
    s_b = Settings(_env_file=None, signing_keys_dir=str(dir_b))
    assert s_b.resolve_master_secret() != master_a1
    assert s_b.resolve_admin_api_token() != token_a1


def test_production_mode_fails_closed_when_secrets_or_keys_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys_dir = tmp_path / "prod_keys"

    # 1. Completely missing secrets/keys in production
    prod_missing = Settings(
        _env_file=None,
        environment="production",
        signing_keys_dir=str(keys_dir),
    )
    assert prod_missing.is_production is True
    with pytest.raises(RuntimeError, match="Production startup aborted"):
        prod_missing.validate_runtime_security()
    with pytest.raises(RuntimeError, match="GHOST_PAPER_MASTER_SECRET"):
        prod_missing.resolve_master_secret()
    with pytest.raises(RuntimeError, match="GHOST_PAPER_ADMIN_TOKEN"):
        prod_missing.resolve_admin_api_token()
    assert not keys_dir.exists()

    # 2. Secrets set, but Ed25519 private signing PEMs missing
    prod_missing_pems = Settings(
        _env_file=None,
        environment="production",
        signing_keys_dir=str(keys_dir),
        ghost_paper_master_secret="a" * 64,
        admin_api_token="prod-custodian-token-32-chars-minimum",
    )
    with pytest.raises(RuntimeError, match="GHOST_PAPER_SIGNING_PRIVATE_KEY_PEM"):
        prod_missing_pems.validate_runtime_security()

    # 3. Verify EnvDevKeyProvider refuses local PEM generation when production is active
    from app import config as config_mod

    monkeypatch.setattr(config_mod.settings, "environment", "production")
    monkeypatch.setattr(config_mod.settings, "signing_keys_dir", str(keys_dir))
    monkeypatch.setattr(config_mod.settings, "ghost_paper_master_secret", "b" * 64)
    monkeypatch.setattr(config_mod.settings, "ghost_paper_signing_private_key_pem", None)
    prod_kp = EnvDevKeyProvider(keys_dir=keys_dir)
    with pytest.raises(RuntimeError, match="Local PEM key generation is disabled in production mode"):
        prod_kp.get_signing_key()
    assert not (keys_dir / "ed25519_signing.pem").exists()

    # 4. Complete explicit production config passes startup validation cleanly
    prod_ok = Settings(
        _env_file=None,
        environment="production",
        signing_keys_dir=str(keys_dir),
        ghost_paper_master_secret="c" * 64,
        admin_api_token="prod-custodian-token-32-chars-minimum",
        ghost_paper_signing_private_key_pem=_generate_ed25519_pem(),
        ghost_paper_registry_signing_private_key_pem=_generate_ed25519_pem(),
        ghost_paper_release_authority_private_key_pem=_generate_ed25519_pem(),
    )
    prod_ok.validate_runtime_security()


def test_clean_environment_fresh_clone_simulation_and_restart_persistence() -> None:
    """
    Simulate a complete fresh teammate clone in isolated empty directories:
    - No .env, no .pgdata, no .keys, no .packages, no .commitments, no .centre_vaults
    - Boot FastAPI -> run Alembic 001..004 -> seed 3,000 questions -> generate 500 papers
    - Run Features 2-4 (encrypt 500 packages, Merkle registry, 3-of-5 release, offline/online setup)
    - Verify logs NEVER expose master secrets, admin tokens, or private PEMs
    - Restart backend in a second independent Python process and verify persisted keys & data work
    """
    sandbox = Path(tempfile.mkdtemp(prefix="ghost_paper_fresh_clone_"))
    try:
        base_env = os.environ.copy()
        for k in [
            "GHOST_PAPER_ENV",
            "GHOST_PAPER_MASTER_SECRET",
            "GHOST_PAPER_ADMIN_TOKEN",
            "GHOST_PAPER_SIGNING_PRIVATE_KEY_PEM",
            "GHOST_PAPER_REGISTRY_SIGNING_PRIVATE_KEY_PEM",
            "GHOST_PAPER_RELEASE_AUTHORITY_PRIVATE_KEY_PEM",
            "DATABASE_URL",
        ]:
            base_env.pop(k, None)

        base_env["PYTHONPATH"] = str(BACKEND_DIR)
        base_env["PG_DATA_DIR"] = str(sandbox / ".pgdata")
        base_env["DATABASE_NAME"] = "ghost_paper_fresh"
        base_env["SIGNING_KEYS_DIR"] = str(sandbox / ".keys")
        base_env["PACKAGE_STORAGE_DIR"] = str(sandbox / ".packages")
        base_env["COMMITMENT_ARCHIVE_DIR"] = str(sandbox / ".commitments")
        base_env["TRUSTEE_KEYS_DIR"] = str(sandbox / ".keys" / "trustees")
        base_env["TRUSTEE_SECRETS_DIR"] = str(sandbox / "secrets")
        base_env["CENTRE_VAULTS_DIR"] = str(sandbox / ".centre_vaults")

        state_file = sandbox / "phase1_state.json"
        phase1_script = f"""
import io, json, logging
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app

log_stream = io.StringIO()
handler = logging.StreamHandler(log_stream)
logging.getLogger().addHandler(handler)
logging.getLogger().setLevel(logging.INFO)

with TestClient(app) as client:
    assert client.get('/api/health').status_code == 200
    admin_token = settings.resolve_admin_api_token()
    headers = {{'X-Admin-Token': admin_token}}
    seed = client.post('/api/factory/seed-benchmark?reset=false', headers=headers)
    assert seed.status_code == 200
    assert seed.json()['questions'] == 3000

    exams = client.get('/api/exams', headers=headers).json()
    exam_id = exams[0]['id']
    gen = client.post('/api/factory/generate', headers=headers, json={{'exam_id': exam_id, 'seed': 202601, 'run_async': False, 'auto_integrate': False}})
    assert gen.status_code == 201, gen.text
    job_id = gen.json()['id']
    assert gen.json()['generated_papers'] == 500

    bulk_enc = client.post('/api/crypto/packages/generate-bulk', headers=headers, json={{'job_id': job_id, 'force_new_version': False}})
    assert bulk_enc.status_code == 200, bulk_enc.text
    assert bulk_enc.json()['created_count'] == 500

    reg = client.post('/api/registry', headers=headers, json={{'exam_id': exam_id, 'job_id': job_id, 'initiated_by': 'fresh-clone-custodian'}})
    assert reg.status_code == 201, reg.text
    reg_id = reg.json()['id']

    trustees = client.post('/api/release/trustees/bootstrap', headers=headers).json()
    assert len(trustees) == 5

    req = client.post('/api/release/requests', headers=headers, json={{
        'exam_id': exam_id, 'registry_id': reg_id, 'release_scope': 'all_centres', 'window_minutes': 240, 'initiated_by': 'fresh-clone-controller'
    }}).json()
    for t in trustees[:3]:
        ap = client.post(f"/api/release/requests/{{req['id']}}/trustee-sign/{{t['id']}}", headers=headers)
        assert ap.status_code == 201, ap.text

    auth = client.post(f"/api/release/requests/{{req['id']}}/authorize", headers=headers)
    assert auth.status_code == 200, auth.text
    assert auth.json()['tokens_issued'] == 500
    assert auth.json()['max_token_bytes'] <= 200

    prestage = client.post('/api/release/offline/prestage', headers=headers, json={{'exam_id': exam_id, 'registry_id': reg_id}})
    assert prestage.status_code == 200, prestage.text
    assert prestage.json()['offline_centres_prestaged'] == 100

    logs_text = log_stream.getvalue()
    master_secret = settings.resolve_master_secret()
    assert master_secret not in logs_text
    assert admin_token not in logs_text
    assert 'BEGIN PRIVATE KEY' not in logs_text

    Path({str(state_file)!r}).write_text(json.dumps({{
        'exam_id': exam_id,
        'job_id': job_id,
        'reg_id': reg_id,
        'req_id': req['id'],
        'master_secret': master_secret,
        'admin_token': admin_token,
    }}), encoding='utf-8')
"""
        r1 = subprocess.run(
            [sys.executable, "-c", phase1_script],
            cwd=str(BACKEND_DIR),
            env=base_env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert r1.returncode == 0, f"Phase 1 failed:\nSTDOUT:\n{r1.stdout}\nSTDERR:\n{r1.stderr}"
        state = json.loads(state_file.read_text(encoding="utf-8"))

        # Verify logs/stdout/stderr from Process 1 never contained the generated secrets
        combined_out_1 = r1.stdout + "\n" + r1.stderr
        assert state["master_secret"] not in combined_out_1
        assert state["admin_token"] not in combined_out_1
        assert "BEGIN PRIVATE KEY" not in combined_out_1

        # Verify persisted secret files exist inside sandbox/.keys
        assert (sandbox / ".keys" / DEV_MASTER_SECRET_FILENAME).exists()
        assert (sandbox / ".keys" / DEV_ADMIN_TOKEN_FILENAME).exists()
        assert (sandbox / ".keys" / "ed25519_signing.pem").exists()
        assert (sandbox / ".keys" / "ed25519_registry_signing.pem").exists()
        assert (sandbox / ".keys" / "ed25519_release_signing.pem").exists()

        # Phase 2: Fresh backend process simulating restart against SAME sandbox directories
        phase2_script = f"""
import json
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app

expected_master = {state['master_secret']!r}
expected_token = {state['admin_token']!r}
exam_id = {state['exam_id']}
job_id = {state['job_id']}
reg_id = {state['reg_id']}
req_id = {state['req_id']}

with TestClient(app) as client:
    assert settings.resolve_master_secret() == expected_master
    assert settings.resolve_admin_api_token() == expected_token
    headers = {{'X-Admin-Token': expected_token}}

    papers = client.get(f'/api/papers?job_id={{job_id}}&page=1&page_size=25', headers=headers).json()
    assert papers['total'] == 500

    ver_pkgs = client.post('/api/crypto/packages/verify-bulk', headers=headers, json={{'job_id': job_id}})
    assert ver_pkgs.status_code == 200, ver_pkgs.text
    assert ver_pkgs.json()['verified_count'] == 500

    ver_reg = client.post(f'/api/registry/{{reg_id}}/verify')
    assert ver_reg.status_code == 200, ver_reg.text
    assert ver_reg.json()['is_valid'] is True
    assert ver_reg.json()['commitment_signature_valid'] is True

    tokens = client.get(f'/api/release/tokens?request_id={{req_id}}&limit=500').json()
    assert len(tokens) == 500
    assert all(tk['token_byte_length'] == 178 for tk in tokens)
    on_tok = next(t for t in tokens if t['connectivity_mode'] == 'online')
    off_tok = next(t for t in tokens if t['connectivity_mode'] == 'offline')

    on_res = client.post(f"/api/release/online/{{on_tok['centre_id']}}/unlock", json={{'token_b64': on_tok['token_b64']}})
    assert on_res.status_code == 200, on_res.text
    assert on_res.json()['unlocked'] is True

    off_res = client.post(f"/api/release/offline/{{off_tok['centre_code']}}/unlock", json={{'token_b64': off_tok['token_b64']}})
    assert off_res.status_code == 200, off_res.text
    assert off_res.json()['unlocked'] is True

    # Also test dev_token CLI helper exits 0 and prints token only interactively
    print('RESTART_PERSISTENCE_OK')
"""
        r2 = subprocess.run(
            [sys.executable, "-c", phase2_script],
            cwd=str(BACKEND_DIR),
            env=base_env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert r2.returncode == 0, f"Phase 2 failed:\nSTDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}"
        assert "RESTART_PERSISTENCE_OK" in r2.stdout

        # Test app.dev_token helper
        r_tok = subprocess.run(
            [sys.executable, "-m", "app.dev_token", "--raw"],
            cwd=str(BACKEND_DIR),
            env=base_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert r_tok.returncode == 0
        assert r_tok.stdout.strip() == state["admin_token"]
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
