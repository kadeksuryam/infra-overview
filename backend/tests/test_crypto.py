"""Tests for core.crypto — Fernet encrypt/decrypt + key rotation.

The legacy crypto module also handled session/CSRF tokens; those are now
owned by Django's session + CsrfViewMiddleware so they're not tested here.
"""
import pytest
from cryptography.fernet import Fernet, InvalidToken

from core.crypto import Crypto


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


def test_encrypt_returns_string(crypto):
    out = crypto.encrypt("plaintext")
    assert isinstance(out, str)
    assert out != "plaintext"


def test_round_trip(crypto):
    assert crypto.decrypt(crypto.encrypt("hello world")) == "hello world"


def test_unicode_round_trip(crypto):
    assert crypto.decrypt(crypto.encrypt("héllo · 🚀")) == "héllo · 🚀"


def test_decrypt_wrong_key_raises():
    a = Crypto(key=Fernet.generate_key())
    b = Crypto(key=Fernet.generate_key())
    token = a.encrypt("secret")
    with pytest.raises(InvalidToken):
        b.decrypt(token)


def test_invalid_token_raises(crypto):
    with pytest.raises(InvalidToken):
        crypto.decrypt("not-a-real-token")


def test_each_encrypt_unique(crypto):
    """Fernet adds an IV → two encryptions of the same plaintext differ."""
    assert crypto.encrypt("same") != crypto.encrypt("same")


def test_multifernet_rotation(monkeypatch):
    """ENCRYPTION_KEY may be a comma-separated list — first key encrypts,
    all keys can decrypt. Verifies the rotation contract from the legacy
    Crypto class."""
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    # Encrypt with old single-key crypto
    old = Crypto(key=old_key.encode())
    blob = old.encrypt("legacy-secret")

    # New process: ENCRYPTION_KEY = "new,old"  (new is the active encryption key)
    monkeypatch.setenv("ENCRYPTION_KEY", f"{new_key},{old_key}")
    rotated = Crypto()
    # Can decrypt the old blob
    assert rotated.decrypt(blob) == "legacy-secret"
    # New writes are encrypted with the new key
    new_blob = rotated.encrypt("new-secret")
    # And the old single-key crypto cannot decrypt the new blob
    with pytest.raises(InvalidToken):
        old.decrypt(new_blob)
