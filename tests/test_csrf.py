"""Tests for CSRF token generation and validation."""
import time

import pytest
from cryptography.fernet import Fernet

from app.crypto import Crypto


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


def test_generate_csrf_token(crypto):
    token = crypto.generate_csrf_token()
    assert isinstance(token, str)
    assert len(token) > 0


def test_verify_valid_csrf_token(crypto):
    token = crypto.generate_csrf_token()
    assert crypto.verify_csrf_token(token) is True


def test_verify_invalid_csrf_token(crypto):
    assert crypto.verify_csrf_token("invalid-token") is False


def test_verify_empty_csrf_token(crypto):
    assert crypto.verify_csrf_token("") is False


def test_csrf_tokens_are_unique(crypto):
    t1 = crypto.generate_csrf_token()
    t2 = crypto.generate_csrf_token()
    assert t1 != t2


def test_csrf_token_from_different_key():
    crypto1 = Crypto(key=Fernet.generate_key())
    crypto2 = Crypto(key=Fernet.generate_key())
    token = crypto1.generate_csrf_token()
    assert crypto2.verify_csrf_token(token) is False


def test_csrf_token_respects_ttl(crypto):
    """CSRF tokens should be validated with a TTL window."""
    token = crypto.generate_csrf_token()
    # Valid within default TTL
    assert crypto.verify_csrf_token(token, ttl=3600) is True


def test_session_token_not_valid_as_csrf(crypto):
    """Session tokens should not pass CSRF validation."""
    session = crypto.create_session_token()
    assert crypto.verify_csrf_token(session) is False
