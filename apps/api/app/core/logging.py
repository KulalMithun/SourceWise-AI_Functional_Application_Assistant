"""Structured JSON logging with request_id/project_id context and secret scrubbing."""

import logging
import re
import sys
from typing import Any

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars, merge_contextvars

from app.core.redaction import redact_secrets

_EXTRA_KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bgsk_[A-Za-z0-9_]{16,}\b"),
    re.compile(r"\bsk-or-v1-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bfw_[A-Za-z0-9]{16,}\b"),
)

_SENSITIVE_LOG_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "password",
    "password_hash",
    "secret",
    "api_key",
    "encrypted_api_key",
    "fallback_api_key",
    "authorization",
    "pat",
    "encrypted_token",
    "code_content",
    "snippet",
}


def scrub_log_string(value: str) -> str:
    """Remove secret key patterns and bearer headers from arbitrary log strings."""
    cleaned, _ = redact_secrets(value)
    for pattern in _EXTRA_KEY_PATTERNS:
        cleaned = pattern.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned


def _scrub_sensitive_fields(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Redact any accidentally passed secrets, tokens, or raw source code from log events."""
    for key in list(event_dict.keys()):
        lowered = key.lower()
        if any(sensitive in lowered for sensitive in _SENSITIVE_LOG_KEYS):
            event_dict[key] = "[REDACTED]"
            continue
        val = event_dict[key]
        if isinstance(val, str):
            event_dict[key] = scrub_log_string(val)
    return event_dict


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog and stdlib logging to emit structured JSON lines."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    shared_processors: list[Any] = [
        merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _scrub_sensitive_fields,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger."""
    return structlog.get_logger(name)  # type: ignore[no-any-return]


__all__ = ["bind_contextvars", "clear_contextvars", "configure_logging", "get_logger"]
