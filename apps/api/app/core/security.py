"""Cryptographic primitives: Argon2id passwords, JWT access tokens, and Fernet encryption."""

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import Settings

_PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

_PASSWORD_UPPER_RE = re.compile(r"[A-Z]")
_PASSWORD_LOWER_RE = re.compile(r"[a-z]")
_PASSWORD_DIGIT_OR_SPECIAL_RE = re.compile(r"[0-9!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>/?]")

_COMMON_BREACHED_PASSWORDS = {
    "password123!",
    "password1234",
    "qwerty12345!",
    "admin123456!",
    "welcome1234!",
    "letmein1234!",
    "changeme123!",
    "p@ssword1234",
    "passw0rd123!",
    "1234567890aa",
}


def validate_password_policy(password: str, *, email: str | None = None) -> list[str]:
    """Validate password complexity, breach list, and email checks; return readable failures."""
    failures: list[str] = []
    if len(password) < 10:
        failures.append("Password must be at least 10 characters long.")
    if len(password) > 128:
        failures.append("Password must be 128 characters or fewer.")
    if not _PASSWORD_UPPER_RE.search(password):
        failures.append("Password must include at least one uppercase letter.")
    if not _PASSWORD_LOWER_RE.search(password):
        failures.append("Password must include at least one lowercase letter.")
    if not _PASSWORD_DIGIT_OR_SPECIAL_RE.search(password):
        failures.append("Password must include at least one digit or special character.")
    normalized = password.strip().lower()
    if normalized in _COMMON_BREACHED_PASSWORDS:
        failures.append("Password is too common or appears in known password breach lists.")
    if email:
        normalized_email = email.strip().lower()
        local_part = normalized_email.split("@", 1)[0]
        if normalized == normalized_email or (len(local_part) >= 4 and normalized == local_part):
            failures.append("Password must not match your email address.")
    return failures


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def constant_time_equals(a: str, b: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Hash an opaque refresh or CSRF token with SHA-256 for safe storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AccessTokenClaims:
    """Decoded claims from a verified JWT access token."""

    user_id: str
    email: str
    role: str
    org_id: str
    session_id: str
    jti: str


def create_access_token(
    *,
    settings: Settings,
    user_id: str,
    email: str,
    role: str,
    org_id: str,
    session_id: str,
) -> str:
    """Issue a short-lived signed HS256 JWT access token."""
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=settings.jwt_access_token_ttl_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "role": role,
        "org_id": org_id,
        "sid": session_id,
        "jti": str(uuid4()),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims | None:
    """Verify and decode a JWT access token; return None if invalid or expired."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat", "type", "role", "org_id", "sid"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    return AccessTokenClaims(
        user_id=str(payload["sub"]),
        email=str(payload.get("email", "")),
        role=str(payload["role"]),
        org_id=str(payload["org_id"]),
        session_id=str(payload["sid"]),
        jti=str(payload.get("jti", "")),
    )


class TokenEncryptor:
    """MultiFernet envelope encryptor for repository access tokens with rotation support."""

    def __init__(self, primary_key: str, previous_keys: list[str] | None = None) -> None:
        fernets = [Fernet(primary_key.encode("utf-8"))]
        for old_key in previous_keys or []:
            if old_key:
                fernets.append(Fernet(old_key.encode("utf-8")))
        self._multi = MultiFernet(fernets)

    @classmethod
    def from_settings(cls, settings: Settings) -> "TokenEncryptor":
        return cls(
            primary_key=settings.token_encryption_key,
            previous_keys=settings.previous_encryption_keys_list,
        )

    def encrypt(self, plaintext_token: str) -> str:
        """Encrypt a secret repository PAT for database storage."""
        return self._multi.encrypt(plaintext_token.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a stored repository PAT; raises ValueError on invalid token."""
        try:
            return self._multi.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt repository credential.") from exc

    def rotate(self, ciphertext: str) -> str:
        """Re-encrypt ciphertext under the current primary key during key rotation."""
        try:
            return self._multi.rotate(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to rotate repository credential.") from exc
