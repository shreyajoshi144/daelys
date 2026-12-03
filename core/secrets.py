"""Encryption for secrets a workspace stores in the database (its own model API key).

Fernet (AES-128-CBC with an HMAC) from `cryptography`. The Fernet key is the SHA-256 of DAELYS_SECRETS_KEY,
so any long random string works (such as a value a host generates). The plaintext never leaves the server:
the API returns only a hint (the last four characters).
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from core.config import get_settings
from core.errors import NotConfigured


class SecretUnreadable(Exception):
    """The stored ciphertext can't be decrypted, usually because DAELYS_SECRETS_KEY changed."""


def _fernet() -> Fernet:
    key = get_settings().daelys_secrets_key
    if key is None:
        raise NotConfigured("DAELYS_SECRETS_KEY is not set, so workspaces can't store their own API keys")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.get_secret_value().encode()).digest()))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise SecretUnreadable("stored key can't be decrypted; save it again in Settings") from exc


def hint(plaintext: str) -> str:
    return f"…{plaintext[-4:]}" if len(plaintext) >= 8 else "…"
