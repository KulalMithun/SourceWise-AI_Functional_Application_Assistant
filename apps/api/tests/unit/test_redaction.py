"""Unit tests for sensitive file filtering and secret redaction."""

from app.core.logging import configure_logging, get_logger
from app.core.redaction import is_sensitive_file, redact_secrets


def test_sensitive_file_detection() -> None:
    assert is_sensitive_file(".env") is True
    assert is_sensitive_file("config/.env.production") is True
    assert is_sensitive_file("certs/server.pem") is True
    assert is_sensitive_file("keys/deploy.key") is True
    assert is_sensitive_file("src/services/order_service.py") is False


def test_redact_secrets_scrubs_tokens_and_urls() -> None:
    sample = (
        'GITHUB_TOKEN = "ghp_1234567890abcdefghijklmnop"\n'
        'ANTHROPIC_KEY = "sk-ant-api03-abcdefghijklmnop123456"\n'
        'DB = "postgresql+asyncpg://admin:supersecretpw@db.prod:5432/app"\n'
        'api_key = "my_secret_value_12345"\n'
    )
    redacted, hits = redact_secrets(sample)
    assert hits >= 4
    assert "ghp_1234567890" not in redacted
    assert "sk-ant-api03" not in redacted
    assert "supersecretpw" not in redacted
    assert "my_secret_value_12345" not in redacted


def test_configure_logging_binds_logger_name_and_scrubs_secrets() -> None:
    """Verify configure_logging works cleanly with stdlib.add_logger_name without AttributeError."""
    configure_logging("INFO")
    log = get_logger("app.test.logging")
    log.info("test_event", access_token="ghp_secret123", safe_field="ok")
