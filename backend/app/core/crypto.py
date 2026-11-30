"""Encryption at rest: integration credentials and run logs."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import Settings

log = logging.getLogger(__name__)
_DEV_KEY_FILE = ".switchboard-dev-key"


class CredentialError(RuntimeError):
    pass


_cache: dict[str, Fernet] = {}


def _fernet(settings: Settings) -> Fernet:
    key = settings.app_secret_key.get_secret_value() if settings.app_secret_key else f"dev:{os.getcwd()}"
    if key not in _cache:
        _cache[key] = _make_fernet(settings)
    return _cache[key]


def _make_fernet(settings: Settings) -> Fernet:
    if settings.app_secret_key:
        raw = settings.app_secret_key.get_secret_value().encode()
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw).digest()))
    if settings.environment == "production":
        raise CredentialError("APP_SECRET_KEY must be set in production")
    # Development convenience: a random key persisted locally (never committed).
    if not os.path.exists(_DEV_KEY_FILE):
        with open(_DEV_KEY_FILE, "wb") as fh:
            fh.write(Fernet.generate_key())
        os.chmod(_DEV_KEY_FILE, 0o600)
        log.warning("APP_SECRET_KEY not set; generated a development key in %s", _DEV_KEY_FILE)
    with open(_DEV_KEY_FILE, "rb") as fh:
        return Fernet(fh.read().strip())


def encrypt(settings: Settings, data: dict[str, Any]) -> str:
    return _fernet(settings).encrypt(json.dumps(data).encode()).decode()


def decrypt(settings: Settings, token: str) -> dict[str, Any]:
    try:
        return dict(json.loads(_fernet(settings).decrypt(token.encode())))
    except (InvalidToken, ValueError) as exc:
        raise CredentialError("Stored credentials could not be decrypted (was APP_SECRET_KEY changed?)") from exc


def encrypt_bytes(settings: Settings, data: bytes) -> str:
    return _fernet(settings).encrypt(data).decode()


def decrypt_bytes(settings: Settings, token: str) -> bytes:
    try:
        return _fernet(settings).decrypt(token.encode())
    except InvalidToken as exc:
        raise CredentialError("Stored data could not be decrypted (was APP_SECRET_KEY changed?)") from exc


def hint(value: str) -> str:
    """A non-reversible display hint for a secret, e.g. 'ghp_…9fK2'."""
    return f"{value[:4]}…{value[-4:]}" if len(value) >= 12 else "••••"
