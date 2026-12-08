"""Unit tests for Argon2id passwords, JWT tokens, and Fernet key rotation."""

from app.core.config import Settings
from app.core.security import (
    TokenEncryptor,
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password_policy,
    verify_password,
)
from cryptography.fernet import Fernet


def test_password_policy_enforcement() -> None:
    assert validate_password_policy("short")
    assert validate_password_policy("alllowercase123")
    assert validate_password_policy("NoDigitsOrSpecials")
    assert validate_password_policy("Password123!")
    assert validate_password_policy("Alice.PM123!", email="Alice.PM123!@example.com")
    assert validate_password_policy("alice_pm123!", email="alice_pm123!@example.com")
    assert validate_password_policy("ValidPassw0rd!", email="alice@example.com") == []


def test_argon2id_hashing_and_verification() -> None:
    hashed = hash_password("StrongPassw0rd!")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPassw0rd!", hashed) is True
    assert verify_password("WrongPassw0rd!", hashed) is False


def test_jwt_access_token_roundtrip(test_settings: Settings) -> None:
    token = create_access_token(
        settings=test_settings,
        user_id="user-123",
        email="pm@example.com",
        role="member",
        org_id="org-1",
        session_id="sess-9",
    )
    claims = decode_access_token(token, test_settings)
    assert claims is not None
    assert claims.user_id == "user-123"
    assert claims.role == "member"
    assert claims.session_id == "sess-9"
    assert decode_access_token(token + "tamper", test_settings) is None


def test_fernet_envelope_encryption_and_key_rotation() -> None:
    old_key = Fernet.generate_key().decode("utf-8")
    new_key = Fernet.generate_key().decode("utf-8")

    old_encryptor = TokenEncryptor(primary_key=old_key)
    ciphertext = old_encryptor.encrypt("ghp_super_secret_token_value")
    assert "ghp_super_secret_token_value" not in ciphertext

    rotated_encryptor = TokenEncryptor(primary_key=new_key, previous_keys=[old_key])
    assert rotated_encryptor.decrypt(ciphertext) == "ghp_super_secret_token_value"

    new_ciphertext = rotated_encryptor.rotate(ciphertext)
    new_only_encryptor = TokenEncryptor(primary_key=new_key)
    assert new_only_encryptor.decrypt(new_ciphertext) == "ghp_super_secret_token_value"
