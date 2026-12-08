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
    assert cfg.allow_demo_accounts is False
    assert cfg.is_demo_account_blocked("admin@sourcewise.dev") is True
    assert cfg.is_demo_account_blocked("usera@sourcewise.dev") is True
    assert cfg.is_demo_account_blocked("userb@sourcewise.dev") is True
    assert cfg.is_demo_account_blocked("demo.pm@sourcewise.dev") is True
    assert cfg.is_demo_account_blocked("founder@company.com") is False


async def test_seed_database_skips_when_allow_demo_accounts_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.db import seed as seed_module

    called = False

    def _fail_if_called(_settings: Settings) -> None:
        nonlocal called
        called = True
        raise AssertionError("init_db_engine must not run when allow_demo_accounts is false")

    monkeypatch.setattr(seed_module, "get_settings", lambda: Settings(allow_demo_accounts=False))
    monkeypatch.setattr(seed_module, "init_db_engine", _fail_if_called)

    await seed_module.seed_database()
    assert called is False
