"""Credential encryption (Fernet, keyed by ENCRYPTION_KEY)."""

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class CredentialError(Exception):
    pass


def available() -> bool:
    return bool(get_settings().encryption_key)


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if not key:
        raise CredentialError(
            "ENCRYPTION_KEY is not set on the server, so credentials cannot be stored safely."
        )
    try:
        return Fernet(key.encode())
    except ValueError as exc:
        raise CredentialError("ENCRYPTION_KEY is not a valid Fernet key.") from exc


def encrypt(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt(token: str) -> dict[str, Any]:
    try:
        return dict(json.loads(_fernet().decrypt(token.encode())))
    except InvalidToken as exc:
        raise CredentialError(
            "Stored credentials could not be decrypted (was ENCRYPTION_KEY changed?)."
        ) from exc
