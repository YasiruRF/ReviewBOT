import base64
import hashlib
from typing import Sequence

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class EncryptionError(RuntimeError):
    """Raised when credential encryption or decryption fails."""


class CredentialEncryptor:
    """Fernet / MultiFernet authenticated encryption for BYOK API credentials."""

    def __init__(self, keys: str | Sequence[str]) -> None:
        if isinstance(keys, str):
            raw_keys = [k.strip() for k in keys.split(",") if k.strip()]
        else:
            raw_keys = [k.strip() for k in keys if k.strip()]

        if not raw_keys:
            raise EncryptionError("ENCRYPTION_KEY must be configured before encrypting credentials.")

        fernets = [Fernet(self._normalize_key(k)) for k in raw_keys]
        self._fernet = MultiFernet(fernets) if len(fernets) > 1 else fernets[0]

    @staticmethod
    def _normalize_key(key: str) -> bytes:
        raw = key.encode("utf-8")
        try:
            Fernet(raw)
            return raw
        except Exception:
            # Derive a valid 32-byte urlsafe base64 key deterministically if a passphrase was given
            digest = hashlib.sha256(raw).digest()
            return base64.urlsafe_b64encode(digest)

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            raise EncryptionError("Cannot encrypt an empty secret.")
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise EncryptionError("Failed to decrypt credential: invalid token or wrong key.") from exc


def mask_api_key(api_key: str) -> str:
    """Return a safe display hint without exposing the full key."""
    cleaned = api_key.strip()
    if len(cleaned) <= 8:
        return "****"
    prefix = cleaned[:6] if "-" in cleaned[:8] else cleaned[:3]
    return f"{prefix}...{cleaned[-4:]}"
