"""Passwords for site logins and per-download authorization, kept in the OS keyring."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)
SERVICE = "TDM"
_memory: dict[str, str] = {}  # fallback when no keyring backend is available


def _key(scope: str, username: str) -> str:
    return f"{scope}|{username}"


def set_password(scope: str, username: str, password: str) -> None:
    key = _key(scope, username)
    try:
        import keyring

        keyring.set_password(SERVICE, key, password)
    except Exception:  # keyring missing or no backend
        log.warning("keyring unavailable; password kept in memory only")
        _memory[key] = password


def get_password(scope: str, username: str) -> str | None:
    key = _key(scope, username)
    if key in _memory:
        return _memory[key]
    try:
        import keyring

        return keyring.get_password(SERVICE, key)
    except Exception:
        return None


def delete_password(scope: str, username: str) -> None:
    key = _key(scope, username)
    _memory.pop(key, None)
    try:
        import keyring

        keyring.delete_password(SERVICE, key)
    except Exception:
        pass
