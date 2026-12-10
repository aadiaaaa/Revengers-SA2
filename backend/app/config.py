from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Ghost Paper 2.0 — Paper Factory & Cryptographic Vault"
    database_url: str | None = None
    database_name: str = "ghost_paper"
    pg_data_dir: str = str(BACKEND_DIR / ".pgdata")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Feature 2 — Development key management & isolated package storage
    # In production, replace EnvDevKeyProvider with a hardware KMS/HSM implementation.
    ghost_paper_master_secret: str = Field(
        default="ghost-paper-2.0-dev-master-secret-do-not-use-in-prod-7f9a4c",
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
    admin_api_token: str = Field(
        default="ghost-paper-dev-admin-token",
        validation_alias="GHOST_PAPER_ADMIN_TOKEN",
    )

    # Feature 4 — Release authority signing key, trustee keys & simulated centre vaults
    ghost_paper_release_authority_private_key_pem: str | None = Field(
        default=None,
        validation_alias="GHOST_PAPER_RELEASE_AUTHORITY_PRIVATE_KEY_PEM",
    )
    trustee_keys_dir: str = str(BACKEND_DIR / ".keys" / "trustees")
    centre_vaults_dir: str = str(BACKEND_DIR / ".centre_vaults")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
