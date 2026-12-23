from __future__ import annotations

import os
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class CryptoManager:
    """Fernet (AES-128-CBC + HMAC-SHA256) credential encryption backed by data/.secret.key."""

    def __init__(self, key_path: Path | None = None) -> None:
        self._key_path = key_path or get_settings().secret_key_path
        self._fernet: Fernet | None = None

    def _ensure_key(self) -> bytes:
        self._key_path.parent.mkdir(parents=True, exist_ok=True)
        if self._key_path.exists():
            raw = self._key_path.read_bytes().strip()
            if raw:
                return raw

        key = Fernet.generate_key()
        # Create with strict 0600 permissions atomically where supported
        fd = os.open(self._key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, key)
        finally:
            os.close(fd)
        try:
            os.chmod(self._key_path, 0o600)
        except OSError:
            pass
        return key

    @property
    def fernet(self) -> Fernet:
        if self._fernet is None:
            self._fernet = Fernet(self._ensure_key())
        return self._fernet

    def encrypt(self, plaintext: str | None) -> str:
        if not plaintext:
            return ""
        return self.fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str | None) -> str:
        if not ciphertext:
            return ""
        try:
            return self.fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return ""


def mask_secret(secret: str | None) -> str:
    """Return a masked representation like 'sk-****9a2f' without exposing the full secret."""
    if not secret:
        return ""
    text = secret.strip()
    if len(text) <= 6:
        return "*" * len(text)
    if len(text) <= 10:
        return f"{text[:2]}****{text[-2:]}"
    prefix = text[:3] if text[:3].isalnum() or "-" in text[:4] else text[:2]
    if text.startswith("sk-"):
        prefix = "sk-"
    return f"{prefix}****{text[-4:]}"


_default_crypto: CryptoManager | None = None


def get_crypto() -> CryptoManager:
    global _default_crypto
    if _default_crypto is None:
        _default_crypto = CryptoManager()
    return _default_crypto
