import pytest
from pathlib import Path
from cryptography.fernet import Fernet

from app.crypto import Crypto


def test_encrypt_decrypt_with_explicit_key():
    key = Fernet.generate_key()
    crypto = Crypto(key=key)
    plaintext = "my-secret-api-token-123"
    encrypted = crypto.encrypt(plaintext)
    assert encrypted != plaintext
    assert crypto.decrypt(encrypted) == plaintext


def test_different_ciphertexts_for_same_plaintext():
    key = Fernet.generate_key()
    crypto = Crypto(key=key)
    a = crypto.encrypt("same")
    b = crypto.encrypt("same")
    # Fernet uses random IV, so ciphertexts differ
    assert a != b
    assert crypto.decrypt(a) == "same"
    assert crypto.decrypt(b) == "same"


def test_key_auto_generated_and_persisted(tmp_path):
    key_path = str(tmp_path / ".encryption_key")
    crypto1 = Crypto(key_path=key_path)
    encrypted = crypto1.encrypt("hello")

    # Second instance with same key_path should decrypt successfully
    crypto2 = Crypto(key_path=key_path)
    assert crypto2.decrypt(encrypted) == "hello"


def test_key_file_created(tmp_path):
    key_path = tmp_path / ".encryption_key"
    assert not key_path.exists()
    Crypto(key_path=str(key_path))
    assert key_path.exists()
    # Key file should contain a valid Fernet key
    key_data = key_path.read_bytes().strip()
    Fernet(key_data)  # Should not raise


def test_decrypt_with_wrong_key():
    key1 = Fernet.generate_key()
    key2 = Fernet.generate_key()
    crypto1 = Crypto(key=key1)
    crypto2 = Crypto(key=key2)
    encrypted = crypto1.encrypt("secret")
    with pytest.raises(Exception):
        crypto2.decrypt(encrypted)


def test_env_var_key(tmp_path, monkeypatch):
    key = Fernet.generate_key()
    monkeypatch.setenv("ENCRYPTION_KEY", key.decode())
    crypto = Crypto(key_path=str(tmp_path / "unused"))
    encrypted = crypto.encrypt("test")
    assert crypto.decrypt(encrypted) == "test"
    # Key file should NOT be created when env var is used
    assert not (tmp_path / "unused").exists()
