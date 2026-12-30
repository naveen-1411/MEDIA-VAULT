"""Local filesystem object storage fallback."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path


class LocalStorage:
    def __init__(self, root: str | None = None) -> None:
        self.root = Path(root or os.getenv("LOCAL_STORAGE_DIR", "./local_storage")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def validate_key(key: str) -> None:
        if not isinstance(key, str) or not key or "\x00" in key or "\\" in key:
            raise ValueError("Invalid local object key")
        if any(ord(character) < 32 or ord(character) == 127 for character in key):
            raise ValueError("Invalid local object key")
        if key.startswith("/") or re.search(r"://", key):
            raise ValueError("Invalid local object key")
        components = key.split("/")
        if any(component in {"", ".", ".."} for component in components):
            raise ValueError("Invalid local object key")
        if not re.fullmatch(
            r"[A-Za-z0-9_-]{1,36}/(?:image|audio|video)/[A-Za-z0-9_-]{1,128}\.[a-z0-9]{1,10}",
            key,
        ):
            raise ValueError("Invalid local object key")

    def _path(self, key: str) -> Path:
        self.validate_key(key)
        path = (self.root / key).resolve()
        if path != self.root and self.root not in path.parents:
            raise ValueError("Invalid local object key")
        relative = path.relative_to(self.root)
        current = self.root
        for component in relative.parts:
            current = current / component
            if current.is_symlink():
                raise ValueError("Invalid local object key")
        return path

    def upload(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=".upload-", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as temporary:
                temporary.write(data)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, path)
        except Exception:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise

    def download(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()

