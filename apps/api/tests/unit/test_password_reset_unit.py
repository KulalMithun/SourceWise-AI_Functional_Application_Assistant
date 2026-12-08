"""Unit tests for password reset tokens, templates, and safe email logging."""

import logging

from app.core.security import constant_time_equals, generate_opaque_token, hash_token
from app.services.email_provider import (
    ConsoleEmailProvider,
    build_password_changed_email,
    build_password_reset_email,
)


def test_reset_token_entropy_and_sha256_hashing() -> None:
    raw = generate_opaque_token(32)
    assert len(raw) >= 40
    digest = hash_token(raw)
    assert len(digest) == 64
    assert digest != raw
    assert constant_time_equals(digest, hash_token(raw)) is True
    assert constant_time_equals(digest, hash_token(raw + "x")) is False


def test_password_reset_and_confirmation_email_templates() -> None:
    msg = build_password_reset_email(
        to_email="pm@example.com",
        full_name="Alice <PM>",
        reset_url="https://app.example.com/reset-password?token=tok123",
        ttl_minutes=30,
        request_ip="203.0.113.10",
    )
    assert "SourceWise" in msg.text_body
    assert "30 minutes" in msg.text_body
    assert "203.0.113.10" in msg.text_body
    assert "If you did not request a password reset" in msg.text_body
    assert "https://app.example.com/reset-password?token=tok123" in msg.html_body
    assert "Alice &lt;PM&gt;" in msg.html_body
    assert "<img" not in msg.html_body.lower()

    confirm = build_password_changed_email(to_email="pm@example.com", full_name="Alice")
    assert "signed out" in confirm.text_body.lower()
    assert "administrator" in confirm.html_body.lower()


async def test_console_email_provider_never_logs_raw_token(
    caplog: object,
) -> None:
    import pytest

    assert isinstance(caplog, pytest.LogCaptureFixture)
    secret_token = "raw_reset_token_must_never_appear_in_logs_987654"
    provider = ConsoleEmailProvider()
    msg = build_password_reset_email(
        to_email="pm@example.com",
        full_name="Alice",
        reset_url=f"http://localhost:3000/reset-password?token={secret_token}",
        ttl_minutes=30,
        request_ip="127.0.0.1",
    )
    with caplog.at_level(logging.INFO):
        await provider.send_email(msg)

    assert len(provider.outbox) == 1
    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_token not in combined_logs
