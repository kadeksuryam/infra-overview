from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

logger = logging.getLogger(__name__)


class Crypto:
    """Fernet-based encryption for storing API keys at rest.

    Key management: The encryption key can be provided via:
    1. Direct `key` parameter (for testing)
    2. ENCRYPTION_KEY environment variable (recommended for production)
    3. File at `key_path` (auto-generated if missing, with warning)

    Key rotation: Set ENCRYPTION_KEY to a comma-separated list of Fernet keys.
    The first key is used for encryption; all keys are tried for decryption.
    To rotate: generate a new key, prepend it to the list, re-encrypt stored data,
    then remove the old key.
    """

    # Default TTLs as named constants
    SESSION_TTL = 86400   # 24 hours
    CSRF_TTL = 28800      # 8 hours (extended from 1h to support long-lived tabs)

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
                    fernets = [Fernet(p.encode()) for p in parts]
                    self._fernet = MultiFernet(fernets)
                else:
                    self._fernet = Fernet(parts[0].encode())
            except Exception as exc:
                raise ValueError(
                    "ENCRYPTION_KEY environment variable is not a valid Fernet key (or comma-separated list). "
                    "Generate one with: python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
                ) from exc
            return

        path = Path(key_path)
        if path.exists():
            self._fernet = Fernet(path.read_bytes().strip())
        elif require_key:
            raise RuntimeError(
                "ENCRYPTION_KEY environment variable is required in production "
                "(when OVERVIEW_AUTH_PASSWORD is set) but was not found. "
                "Set ENCRYPTION_KEY or place a key file at: " + key_path
            )
        else:
            logger.warning(
                "No ENCRYPTION_KEY env var set and no key file at %s. "
                "Auto-generating key. Set ENCRYPTION_KEY for production use.",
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

    def create_session_token(self) -> str:
        """Create a Fernet-encrypted session token with random data for uniqueness."""
        random_data = secrets.token_bytes(32)
        return self._fernet.encrypt(random_data).decode()

    def verify_session_token(self, token: str, ttl: int | None = None) -> bool:
        """Verify a session token is valid and not expired."""
        try:
            self._fernet.decrypt(token.encode(), ttl=ttl or self.SESSION_TTL)
            return True
        except InvalidToken:
            return False

    def generate_csrf_token(self) -> str:
        """Generate a CSRF token (random bytes, Fernet-encrypted with timestamp)."""
        return self._fernet.encrypt(b"csrf:" + secrets.token_bytes(16)).decode()

    def verify_csrf_token(self, token: str, ttl: int | None = None) -> bool:
        """Verify a CSRF token is valid and not expired."""
        try:
            data = self._fernet.decrypt(token.encode(), ttl=ttl or self.CSRF_TTL)
            return data.startswith(b"csrf:")
        except InvalidToken:
            return False

    @staticmethod
    def session_token_hash(token: str) -> str:
        """Return a SHA-256 hash of a session token for revocation tracking."""
        import hashlib
        return hashlib.sha256(token.encode()).hexdigest()
