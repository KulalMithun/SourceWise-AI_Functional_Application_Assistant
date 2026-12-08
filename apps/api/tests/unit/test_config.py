"""Unit tests for 12-factor configuration and production startup guardrails."""

import pytest
from app.core.config import Settings
from cryptography.fernet import Fernet


def test_production_rejects_default_secrets() -> None:
    with pytest.raises(ValueError, match="Unsafe production configuration"):
        Settings(app_env="production")


def test_production_rejects_debug_and_insecure_cookie() -> None:
    with pytest.raises(ValueError, match="DEBUG must be false"):
        Settings(
            app_env="production",
            jwt_secret_key="prod-secret-that-is-definitely-at-least-32-chars",
            token_encryption_key=Fernet.generate_key().decode("utf-8"),
            debug=True,
            cookie_secure=False,
        )


def test_production_rejects_console_email_and_missing_smtp_host() -> None:
    with pytest.raises(ValueError, match="EMAIL_PROVIDER cannot be 'console'"):
        Settings(
            app_env="production",
            jwt_secret_key="prod-secret-that-is-definitely-at-least-32-chars",
            token_encryption_key=Fernet.generate_key().decode("utf-8"),
            debug=False,
            cookie_secure=True,
            cors_allowed_origins="https://sourcewise.example.com",
            email_provider="console",
        )

    with pytest.raises(ValueError, match="SMTP_HOST must be configured"):
        Settings(
            app_env="production",
            jwt_secret_key="prod-secret-that-is-definitely-at-least-32-chars",
            token_encryption_key=Fernet.generate_key().decode("utf-8"),
            debug=False,
            cookie_secure=True,
            cors_allowed_origins="https://sourcewise.example.com",
            email_provider="smtp",
            smtp_host="",
        )


def test_production_accepts_hardened_settings() -> None:
    cfg = Settings(
        app_env="production",
        jwt_secret_key="prod-secret-that-is-definitely-at-least-32-chars",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        debug=False,
        cookie_secure=True,
        cors_allowed_origins="https://sourcewise.example.com",
        email_provider="smtp",
        smtp_host="smtp.example.com",
    )
    assert cfg.app_env == "production"
    assert cfg.cors_origins_list == ["https://sourcewise.example.com"]
