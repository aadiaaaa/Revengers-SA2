from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings
from app.models import Centre

KDF_ALGORITHM = "HKDF-SHA256"
SIGNATURE_ALGORITHM = "Ed25519"


def compute_centre_credential_hash(centre: Centre) -> str:
    """
    Compute deterministic centre identity credential hash from immutable centre attributes.
    """
    material = f"centre:{centre.id}|{centre.code}|{centre.city}|{centre.region}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class KeyProvider(ABC):
    """
    Abstraction for master-secret KDF and Ed25519 manifest signing.
    Allows swapping the development env-var provider for a hardware KMS/HSM in production.
    """

    @abstractmethod
    def derive_centre_encryption_key(
        self,
        exam_id: int,
        centre_id: int,
        centre_credential_hash: str,
        key_version: int = 1,
    ) -> bytes:
        """Derive a 256-bit (32-byte) centre- and exam-specific encryption key."""

    @abstractmethod
    def get_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        """Return `(signing_key_id, Ed25519PrivateKey)`."""

    @abstractmethod
    def get_public_verification_key(self, signing_key_id: str | None = None) -> tuple[str, Ed25519PublicKey]:
        """Return `(signing_key_id, Ed25519PublicKey)` safe for centre distribution."""

    @abstractmethod
    def get_public_key_pem(self) -> tuple[str, str]:
        """Return `(signing_key_id, pem_string)`."""

    @abstractmethod
    def get_registry_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        """Return `(registry_signing_key_id, Ed25519PrivateKey)` separate from manifest signing."""

    @abstractmethod
    def get_registry_public_verification_key(
        self, signing_key_id: str | None = None
    ) -> tuple[str, Ed25519PublicKey]:
        """Return `(registry_signing_key_id, Ed25519PublicKey)` for Merkle root verification."""

    @abstractmethod
    def get_registry_public_key_pem(self) -> tuple[str, str]:
        """Return `(registry_signing_key_id, pem_string)`."""

    @abstractmethod
    def get_release_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        """Return `(release_signing_key_id, Ed25519PrivateKey)` for release tokens & certificates."""

    @abstractmethod
    def get_release_public_verification_key(
        self, signing_key_id: str | None = None
    ) -> tuple[str, Ed25519PublicKey]:
        """Return `(release_signing_key_id, Ed25519PublicKey)`."""

    @abstractmethod
    def get_release_public_key_pem(self) -> tuple[str, str]:
        """Return `(release_signing_key_id, pem_string)`."""

    @abstractmethod
    def provider_metadata(self) -> dict[str, Any]:
        """Return non-secret key provider metadata."""


class EnvDevKeyProvider(KeyProvider):
    """
    Development key provider backed by protected environment variables and local PEM files.
    NOTE: This is a development provider, NOT a hardware KMS/HSM.
    """

    def __init__(
        self,
        master_secret: str | None = None,
        signing_private_pem: str | None = None,
        registry_signing_private_pem: str | None = None,
        release_signing_private_pem: str | None = None,
        keys_dir: str | Path | None = None,
    ) -> None:
        self._master_secret_bytes = (master_secret or settings.ghost_paper_master_secret).encode("utf-8")
        if len(self._master_secret_bytes) < 16:
            raise ValueError("Master secret must be at least 16 bytes.")
        self._signing_private_pem = signing_private_pem or settings.ghost_paper_signing_private_key_pem
        self._registry_signing_private_pem = (
            registry_signing_private_pem or settings.ghost_paper_registry_signing_private_key_pem
        )
        self._release_signing_private_pem = (
            release_signing_private_pem or settings.ghost_paper_release_authority_private_key_pem
        )
        self._keys_dir = Path(keys_dir or settings.signing_keys_dir)
        self._cached_signing: tuple[str, Ed25519PrivateKey] | None = None
        self._cached_registry_signing: tuple[str, Ed25519PrivateKey] | None = None
        self._cached_release_signing: tuple[str, Ed25519PrivateKey] | None = None

    def derive_centre_encryption_key(
        self,
        exam_id: int,
        centre_id: int,
        centre_credential_hash: str,
        key_version: int = 1,
    ) -> bytes:
        salt_material = f"ghost-paper-2.0|hkdf-salt|v{key_version}|exam:{exam_id}".encode("utf-8")
        salt = hashlib.sha256(salt_material).digest()
        info = (
            f"ghost-paper-2.0|centre-paper-key|exam:{exam_id}|centre:{centre_id}|"
            f"cred:{centre_credential_hash}|v{key_version}"
        ).encode("utf-8")

        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            info=info,
        )
        return hkdf.derive(self._master_secret_bytes)

    def _load_or_create_signing_keypair(self) -> tuple[str, Ed25519PrivateKey]:
        if self._cached_signing is not None:
            return self._cached_signing

        priv_key: Ed25519PrivateKey
        if self._signing_private_pem:
            loaded = serialization.load_pem_private_key(
                self._signing_private_pem.encode("utf-8"),
                password=None,
            )
            if not isinstance(loaded, Ed25519PrivateKey):
                raise ValueError("Configured signing private key is not an Ed25519 key.")
            priv_key = loaded
        else:
            self._keys_dir.mkdir(parents=True, exist_ok=True)
            priv_path = self._keys_dir / "ed25519_signing.pem"
            pub_path = self._keys_dir / "ed25519_public.pem"

            if priv_path.exists():
                loaded = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
                if not isinstance(loaded, Ed25519PrivateKey):
                    raise ValueError("Stored signing private key is not an Ed25519 key.")
                priv_key = loaded
            else:
                priv_key = Ed25519PrivateKey.generate()
                priv_pem = priv_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
                pub_pem = priv_key.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
                priv_path.write_bytes(priv_pem)
                pub_path.write_bytes(pub_pem)

        pub_raw = priv_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        key_id = f"ed25519-{hashlib.sha256(pub_raw).hexdigest()[:12]}"
        self._cached_signing = (key_id, priv_key)
        return self._cached_signing

    def get_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        return self._load_or_create_signing_keypair()

    def get_public_verification_key(self, signing_key_id: str | None = None) -> tuple[str, Ed25519PublicKey]:
        active_id, priv = self._load_or_create_signing_keypair()
        if signing_key_id is not None and signing_key_id != active_id:
            raise KeyError(f"Unknown signing_key_id '{signing_key_id}'; active key is '{active_id}'.")
        return active_id, priv.public_key()

    def get_public_key_pem(self) -> tuple[str, str]:
        key_id, pub = self.get_public_verification_key()
        pem = pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        return key_id, pem

    def _load_or_create_registry_signing_keypair(self) -> tuple[str, Ed25519PrivateKey]:
        if self._cached_registry_signing is not None:
            return self._cached_registry_signing

        priv_key: Ed25519PrivateKey
        if self._registry_signing_private_pem:
            loaded = serialization.load_pem_private_key(
                self._registry_signing_private_pem.encode("utf-8"),
                password=None,
            )
            if not isinstance(loaded, Ed25519PrivateKey):
                raise ValueError("Configured registry signing private key is not an Ed25519 key.")
            priv_key = loaded
        else:
            self._keys_dir.mkdir(parents=True, exist_ok=True)
            priv_path = self._keys_dir / "ed25519_registry_signing.pem"
            pub_path = self._keys_dir / "ed25519_registry_public.pem"

            if priv_path.exists():
                loaded = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
                if not isinstance(loaded, Ed25519PrivateKey):
                    raise ValueError("Stored registry signing private key is not an Ed25519 key.")
                priv_key = loaded
            else:
                priv_key = Ed25519PrivateKey.generate()
                priv_pem = priv_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
                pub_pem = priv_key.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
                priv_path.write_bytes(priv_pem)
                pub_path.write_bytes(pub_pem)

        pub_raw = priv_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        key_id = f"ed25519-reg-{hashlib.sha256(pub_raw).hexdigest()[:12]}"
        self._cached_registry_signing = (key_id, priv_key)
        return self._cached_registry_signing

    def get_registry_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        return self._load_or_create_registry_signing_keypair()

    def get_registry_public_verification_key(
        self, signing_key_id: str | None = None
    ) -> tuple[str, Ed25519PublicKey]:
        active_id, priv = self._load_or_create_registry_signing_keypair()
        if signing_key_id is not None and signing_key_id != active_id:
            raise KeyError(
                f"Unknown registry signing_key_id '{signing_key_id}'; active key is '{active_id}'."
            )
        return active_id, priv.public_key()

    def get_registry_public_key_pem(self) -> tuple[str, str]:
        key_id, pub = self.get_registry_public_verification_key()
        pem = pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        return key_id, pem

    def _load_or_create_release_signing_keypair(self) -> tuple[str, Ed25519PrivateKey]:
        if self._cached_release_signing is not None:
            return self._cached_release_signing

        priv_key: Ed25519PrivateKey
        if self._release_signing_private_pem:
            loaded = serialization.load_pem_private_key(
                self._release_signing_private_pem.encode("utf-8"),
                password=None,
            )
            if not isinstance(loaded, Ed25519PrivateKey):
                raise ValueError("Configured release authority key is not an Ed25519 key.")
            priv_key = loaded
        else:
            self._keys_dir.mkdir(parents=True, exist_ok=True)
            priv_path = self._keys_dir / "ed25519_release_signing.pem"
            pub_path = self._keys_dir / "ed25519_release_public.pem"

            if priv_path.exists():
                loaded = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
                if not isinstance(loaded, Ed25519PrivateKey):
                    raise ValueError("Stored release authority key is not an Ed25519 key.")
                priv_key = loaded
            else:
                priv_key = Ed25519PrivateKey.generate()
                priv_pem = priv_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
                pub_pem = priv_key.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
                priv_path.write_bytes(priv_pem)
                pub_path.write_bytes(pub_pem)

        pub_raw = priv_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        key_id = f"ed25519-rel-{hashlib.sha256(pub_raw).hexdigest()[:12]}"
        self._cached_release_signing = (key_id, priv_key)
        return self._cached_release_signing

    def get_release_signing_key(self) -> tuple[str, Ed25519PrivateKey]:
        return self._load_or_create_release_signing_keypair()

    def get_release_public_verification_key(
        self, signing_key_id: str | None = None
    ) -> tuple[str, Ed25519PublicKey]:
        active_id, priv = self._load_or_create_release_signing_keypair()
        if signing_key_id is not None and signing_key_id != active_id:
            raise KeyError(
                f"Unknown release signing_key_id '{signing_key_id}'; active key is '{active_id}'."
            )
        return active_id, priv.public_key()

    def get_release_public_key_pem(self) -> tuple[str, str]:
        key_id, pub = self.get_release_public_verification_key()
        pem = pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        return key_id, pem

    def provider_metadata(self) -> dict[str, Any]:
        key_id, _ = self.get_signing_key()
        reg_key_id, _ = self.get_registry_signing_key()
        rel_key_id, _ = self.get_release_signing_key()
        return {
            "provider_type": "env_dev_provider",
            "is_hardware_kms": False,
            "kdf_algorithm": KDF_ALGORITHM,
            "encryption_algorithm": "AES-256-GCM",
            "signature_algorithm": SIGNATURE_ALGORITHM,
            "active_signing_key_id": key_id,
            "active_registry_signing_key_id": reg_key_id,
            "active_release_signing_key_id": rel_key_id,
            "note": "Development environment-variable master secret & local PEM signing keys. Replace with HSM/KMS in production.",
        }


_default_provider: KeyProvider | None = None


def get_key_provider() -> KeyProvider:
    global _default_provider
    if _default_provider is None:
        _default_provider = EnvDevKeyProvider()
    return _default_provider
