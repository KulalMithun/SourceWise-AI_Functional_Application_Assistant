"""12-factor application configuration with strict startup validation."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_UNSAFE_JWT_DEFAULT = "dev-only-change-me-in-production-at-least-32-chars"
_UNSAFE_FERNET_DEFAULT = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "SourceWise"
    log_level: str = "INFO"
    debug: bool = False

    database_url: str = (
        "postgresql+asyncpg://sourcewise:sourcewise_dev_password@localhost:5432/sourcewise"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_recycle: int = Field(default=300, ge=30, le=3600)
    db_pool_timeout: int = Field(default=30, ge=5, le=120)
    db_use_null_pool: bool = False
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = Field(default=_UNSAFE_JWT_DEFAULT, min_length=32)
    jwt_access_token_ttl_minutes: int = Field(default=15, ge=5, le=120)
    jwt_refresh_token_ttl_days: int = Field(default=7, ge=1, le=30)
    token_encryption_key: str = _UNSAFE_FERNET_DEFAULT
    token_encryption_previous_keys: str = ""
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cors_allowed_origins: str = "http://localhost:3000"

    login_max_failed_attempts: int = Field(default=5, ge=3, le=20)
    login_lockout_base_seconds: int = Field(default=30, ge=5, le=300)

    llm_provider: str = "anthropic"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_fast_model: str = "claude-3-5-haiku-latest"
    llm_strong_model: str = "claude-sonnet-4-20250514"
    llm_fallback_provider: str = ""
    llm_fallback_model: str = ""
    llm_fallback_base_url: str = ""
    llm_fallback_api_key: str = ""
    llm_rpm_limit: int = Field(default=30, ge=1, le=10000)
    llm_tpm_limit: int = Field(default=12000, ge=100, le=5000000)
    allow_local_llm: bool = False
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    embedding_provider: str = "local"
    embedding_model: str = "local-code-384"
    embedding_dimensions: int = Field(default=384, ge=64, le=3072)
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    voyage_api_key: str = ""

    global_daily_llm_budget_usd: float = Field(default=25.0, ge=0.1)
    project_monthly_llm_budget_usd: float = Field(default=10.0, ge=0.1)
    max_repo_size_mb: int = Field(default=250, ge=1, le=2048)
    max_repo_files: int = Field(default=5000, ge=10, le=50000)
    max_file_size_bytes: int = Field(default=524288, ge=1024, le=5242880)
    ingestion_clone_timeout_seconds: int = Field(default=120, ge=10, le=600)

    allowed_git_hosts: str = "github.com,gitlab.com"
    gitlab_default_base_url: str = "https://gitlab.com"
    allow_local_fixture_repos: bool = False

    artifact_storage_dir: str = "./storage/artifacts"
    sentry_dsn: str = ""
    otel_exporter_otlp_endpoint: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = ""

    demo_mode: bool = False
    allow_demo_accounts: bool = False
    demo_readonly_email: str = "demo.pm@sourcewise.dev"

    admin_email: str = ""
    admin_password: str = ""
    admin_full_name: str = "Workspace Admin"
    default_org_name: str = "SourceWise"
    default_org_slug: str = "default"

    email_provider: Literal["console", "smtp", "disabled"] = "console"
    email_from: str = "SourceWise <no-reply@sourcewise.local>"
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    frontend_base_url: str = "http://localhost:3000"
    password_reset_token_ttl_minutes: int = Field(default=30, ge=5, le=120)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def allowed_git_hosts_set(self) -> set[str]:
        return {h.strip().lower() for h in self.allowed_git_hosts.split(",") if h.strip()}

    @property
    def previous_encryption_keys_list(self) -> list[str]:
        return [k.strip() for k in self.token_encryption_previous_keys.split(",") if k.strip()]

    @property
    def seeded_demo_emails(self) -> set[str]:
        """Emails of the 4 built-in starter/demo accounts gated by ALLOW_DEMO_ACCOUNTS."""
        return {
            "admin@sourcewise.dev",
            "usera@sourcewise.dev",
            "userb@sourcewise.dev",
            self.demo_readonly_email.strip().lower(),
        }

    def is_demo_account_blocked(self, email: str) -> bool:
        """Return True when a seeded starter/demo account is disabled by ALLOW_DEMO_ACCOUNTS."""
        if self.allow_demo_accounts:
            return False
        return email.strip().lower() in self.seeded_demo_emails

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        """Refuse to boot in production with insecure secrets, debug flags, or open CORS."""
        if self.app_env == "production":
            errors: list[str] = []
            if self.jwt_secret_key == _UNSAFE_JWT_DEFAULT:
                errors.append("JWT_SECRET_KEY must not use the development default in production.")
            if self.token_encryption_key == _UNSAFE_FERNET_DEFAULT:
                errors.append(
                    "TOKEN_ENCRYPTION_KEY must not use the development default in production."
                )
            if self.debug:
                errors.append("DEBUG must be false in production.")
            if not self.cookie_secure:
                errors.append("COOKIE_SECURE must be true in production.")
            if "*" in self.cors_origins_list:
                errors.append("CORS_ALLOWED_ORIGINS must not contain '*' in production.")
            if self.email_provider == "console":
                errors.append(
                    "EMAIL_PROVIDER cannot be 'console' in production; set 'smtp' or 'disabled'."
                )
            if self.email_provider == "smtp" and not self.smtp_host.strip():
                errors.append("SMTP_HOST must be configured when EMAIL_PROVIDER is 'smtp'.")
            if errors:
                raise ValueError("Unsafe production configuration: " + " ".join(errors))
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
