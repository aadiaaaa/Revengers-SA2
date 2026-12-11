from __future__ import annotations

import os
from pathlib import Path
import secrets
from typing import Callable

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent

DEV_MASTER_SECRET_FILENAME = "dev_master_secret.key"
DEV_ADMIN_TOKEN_FILENAME = "dev_admin_token.txt"


def _restrict_file_permissions(path: Path) -> None:
    try:
        os.chmod(path, 0o700 if path.is_dir() else 0o600)
    except OSError:
        pass
    if os.name == "nt":
        try:
            import getpass
            import subprocess

            user = os.environ.get("USERNAME") or getpass.getuser()
            domain = os.environ.get("USERDOMAIN", "")
            principal = f"{domain}\\{user}" if domain else user
            perm = "(OI)(CI)F" if path.is_dir() else "F"
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{principal}:{perm}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=5,
            )
        except Exception:
            pass


def _resolve_or_generate_dev_secret(
    configured_value: str | None,
    filename: str,
    keys_dir: str | Path,
    generator: Callable[[], str],
    env_var_name: str,
    min_bytes: int,
    is_production: bool,
) -> str:
    if configured_value is not None and configured_value.strip():
        val = configured_value.strip()
        if len(val.encode("utf-8")) < min_bytes:
            raise RuntimeError(f"{env_var_name} must be at least {min_bytes} bytes.")
        return val

    if is_production:
        raise RuntimeError(
            f"Missing required production secret {env_var_name}. "
            "Automatic fallback secret generation is disabled in production mode."
        )

    target_dir = Path(keys_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    secret_path = target_dir / filename
    if secret_path.exists():
        existing = secret_path.read_text(encoding="utf-8").strip()
        if len(existing.encode("utf-8")) >= min_bytes:
            return existing

    generated = generator()
    secret_path.write_text(generated + "\n", encoding="utf-8")
    _restrict_file_permissions(secret_path)
    return generated


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    environment: str = Field(
        default="development",
        validation_alias="GHOST_PAPER_ENV",
    )
    app_name: str = "VAYRON — Paper Factory & Cryptographic Vault"
    database_url: str | None = None
    database_name: str = "ghost_paper"
    pg_data_dir: str = str(BACKEND_DIR / ".pgdata")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://tauri.localhost,tauri://localhost"

    # Feature 2 — Key management & isolated package storage
    # In production (GHOST_PAPER_ENV=production), set all secrets/keys explicitly via env or KMS/HSM.
    ghost_paper_master_secret: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_MASTER_SECRET",
    )
    ghost_paper_signing_private_key_pem: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_SIGNING_PRIVATE_KEY_PEM",
    )
    signing_keys_dir: str = str(BACKEND_DIR / ".keys")
    package_storage_dir: str = str(BACKEND_DIR / ".packages")

    # Feature 3 — Separate registry root signing key, commitment archive & admin auth
    ghost_paper_registry_signing_private_key_pem: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_REGISTRY_SIGNING_PRIVATE_KEY_PEM",
    )
    commitment_archive_dir: str = str(BACKEND_DIR / ".commitments")
    admin_api_token: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_ADMIN_TOKEN",
    )

    # Feature 4 — Release authority signing key, trustee keys & simulated centre vaults
    ghost_paper_release_authority_private_key_pem: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_RELEASE_AUTHORITY_PRIVATE_KEY_PEM",
    )
    trustee_keys_dir: str = str(BACKEND_DIR / ".keys" / "trustees")
    trustee_secrets_dir: str = str(BACKEND_DIR / "secrets")
    centre_vaults_dir: str = str(BACKEND_DIR / ".centre_vaults")

    # VAYRON SENTINEL — Phase 1 configurable escalation & monitoring parameters
    sentinel_agent_state_dir: str = str(BACKEND_DIR / ".sentinel_agent")
    sentinel_warning_window_minutes: int = 30
    sentinel_escalation_attempt_threshold: int = 3
    sentinel_dedup_window_seconds: int = 60
    sentinel_offline_heartbeat_timeout_seconds: int = 180
    sentinel_agent_rate_limit_per_min: int = 120
    sentinel_timestamp_skew_seconds: int = 300

    # Stage 1 SMS Offline Release Provider Configuration (all credentials strictly via env)
    sms_provider: str = Field(default="mock", validation_alias="GHOST_SMS_PROVIDER")
    sms_segment_max_chars: int = 153
    sms_reassembly_timeout_seconds: int = 900
    twilio_account_sid: str | None = Field(default=None, validation_alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str | None = Field(default=None, validation_alias="TWILIO_AUTH_TOKEN")
    twilio_from_number: str | None = Field(default=None, validation_alias="TWILIO_FROM_NUMBER")
    msg91_auth_key: str | None = Field(default=None, validation_alias="MSG91_AUTH_KEY")
    msg91_sender_id: str | None = Field(default=None, validation_alias="MSG91_SENDER_ID")

    @field_validator(
        "pg_data_dir",
        "signing_keys_dir",
        "package_storage_dir",
        "commitment_archive_dir",
        "trustee_keys_dir",
        "trustee_secrets_dir",
        "centre_vaults_dir",
        "sentinel_agent_state_dir",
        mode="before",
    )
    @classmethod
    def _anchor_relative_dirs_to_backend(cls, value: object) -> object:
        """
        Ensure relative paths (e.g. `.pgdata` in `.env`) always resolve inside BACKEND_DIR
        regardless of the process working directory, preventing accidental creation of a
        second empty PostgreSQL cluster or key store.
        """
        if isinstance(value, str) and value.strip():
            p = Path(value.strip())
            if not p.is_absolute():
                return str((BACKEND_DIR / p).resolve())
        return value

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"prod", "production"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def resolve_master_secret(self) -> str:
        return _resolve_or_generate_dev_secret(
            configured_value=self.ghost_paper_master_secret,
            filename=DEV_MASTER_SECRET_FILENAME,
            keys_dir=self.signing_keys_dir,
            generator=lambda: secrets.token_hex(32),
            env_var_name="GHOST_PAPER_MASTER_SECRET",
            min_bytes=32 if self.is_production else 16,
            is_production=self.is_production,
        )

    def resolve_admin_api_token(self) -> str:
        return _resolve_or_generate_dev_secret(
            configured_value=self.admin_api_token,
            filename=DEV_ADMIN_TOKEN_FILENAME,
            keys_dir=self.signing_keys_dir,
            generator=lambda: secrets.token_urlsafe(32),
            env_var_name="GHOST_PAPER_ADMIN_TOKEN",
            min_bytes=24 if self.is_production else 16,
            is_production=self.is_production,
        )

    def validate_runtime_security(self) -> None:
        if self.is_production:
            errors: list[str] = []
            for label, val, min_bytes in [
                ("GHOST_PAPER_MASTER_SECRET", self.ghost_paper_master_secret, 32),
                ("GHOST_PAPER_ADMIN_TOKEN", self.admin_api_token, 24),
            ]:
                if not val or not val.strip():
                    errors.append(f"{label} is missing")
                elif len(val.strip().encode("utf-8")) < min_bytes:
                    errors.append(f"{label} must be at least {min_bytes} bytes")

            for pem_var, pem_val in [
                ("GHOST_PAPER_SIGNING_PRIVATE_KEY_PEM", self.ghost_paper_signing_private_key_pem),
                (
                    "GHOST_PAPER_REGISTRY_SIGNING_PRIVATE_KEY_PEM",
                    self.ghost_paper_registry_signing_private_key_pem,
                ),
                (
                    "GHOST_PAPER_RELEASE_AUTHORITY_PRIVATE_KEY_PEM",
                    self.ghost_paper_release_authority_private_key_pem,
                ),
            ]:
                if not pem_val or not pem_val.strip():
                    errors.append(f"{pem_var} is missing")

            if errors:
                raise RuntimeError(
                    "Production startup aborted due to missing/invalid security configuration: "
                    + "; ".join(errors)
                )
            return

        # Development / test mode: ensure cryptographically random local secrets exist in ignored .keys/
        self.resolve_master_secret()
        self.resolve_admin_api_token()


settings = Settings()
