"""Fernet-based at-rest encryption for provider credentials and other secrets.

Direct port of `app/crypto.py` minus the session/CSRF token helpers — Django's
built-in session + CSRF middleware now handles those. Only `encrypt` /
`decrypt` remain, used at the repository boundary when reading/writing
encrypted columns on AdminCustomer and AdminProvider.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, MultiFernet

logger = logging.getLogger(__name__)


class Crypto:
    """Fernet-based encryption for storing API keys at rest.

    Key management priority:
      1. Direct `key=` parameter (tests).
      2. `ENCRYPTION_KEY` env var. A comma-separated list activates
         MultiFernet key rotation; the first key encrypts, all keys decrypt.
      3. File at `key_path` (auto-generated if missing and not `require_key`).
    """

    def __init__(
        self,
        key: bytes | None = None,
        key_path: str = "data/.encryption_key",
        require_key: bool = False,
    ) -> None:
        if key:
            self._fernet = Fernet(key)
            return

        env_key = os.environ.get("ENCRYPTION_KEY")
        if env_key:
            try:
                parts = [p.strip() for p in env_key.split(",") if p.strip()]
                if len(parts) > 1:
                    self._fernet = MultiFernet([Fernet(p.encode()) for p in parts])
                else:
                    self._fernet = Fernet(parts[0].encode())
            except Exception as exc:
                raise ValueError(
                    "ENCRYPTION_KEY env var is not a valid Fernet key (or "
                    "comma-separated list). Generate one with: "
                    "python -c 'from cryptography.fernet import Fernet; "
                    "print(Fernet.generate_key().decode())'"
                ) from exc
            return

        path = Path(key_path)
        if path.exists():
            self._fernet = Fernet(path.read_bytes().strip())
            return

        if require_key:
            raise RuntimeError(
                "ENCRYPTION_KEY is required in production but was not found. "
                f"Set ENCRYPTION_KEY or place a key file at: {key_path}"
            )

        logger.warning(
            "No ENCRYPTION_KEY env var set and no key file at %s. "
            "Auto-generating a development key.",
            key_path,
        )
        new_key = Fernet.generate_key()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(new_key)
        path.chmod(0o600)
        self._fernet = Fernet(new_key)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        return self._fernet.decrypt(ciphertext.encode()).decode()


_default: Crypto | None = None


def get_crypto() -> Crypto:
    """Return the process-wide Crypto instance, constructing it lazily."""
    global _default
    if _default is None:
        _default = Crypto()
    return _default


def reset_crypto() -> None:
    """Reset the cached singleton (used in tests)."""
    global _default
    _default = None
