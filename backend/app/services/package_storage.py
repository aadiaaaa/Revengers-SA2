from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.config import settings


class PackageStorageError(Exception):
    """Raised on invalid or failing package storage operations."""


class PackageStorage(ABC):
    """Object-storage abstraction for encrypted examination packages."""

    @abstractmethod
    def put_package(self, storage_key: str, data: bytes) -> None:
        """Persist encrypted package bytes under an opaque storage key."""

    @abstractmethod
    def get_package(self, storage_key: str) -> bytes:
        """Read encrypted package bytes by storage key."""

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Check whether an object exists for storage_key."""


class LocalDirectoryPackageStorage(PackageStorage):
    """Filesystem-backed encrypted package store with strict path-traversal confinement."""

    def __init__(self, root_dir: str | Path | None = None) -> None:
        self._root = Path(root_dir or settings.package_storage_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        candidate = (self._root / storage_key).resolve()
        if self._root not in candidate.parents and candidate != self._root:
            raise PackageStorageError("Invalid storage key path traversal attempt.")
        return candidate

    def put_package(self, storage_key: str, data: bytes) -> None:
        target = self._resolve_safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get_package(self, storage_key: str) -> bytes:
        target = self._resolve_safe_path(storage_key)
        if not target.exists():
            raise PackageStorageError("Encrypted package object not found in storage.")
        return target.read_bytes()

    def exists(self, storage_key: str) -> bool:
        target = self._resolve_safe_path(storage_key)
        return target.exists()


_default_storage: PackageStorage | None = None


def get_package_storage() -> PackageStorage:
    global _default_storage
    if _default_storage is None:
        _default_storage = LocalDirectoryPackageStorage()
    return _default_storage
