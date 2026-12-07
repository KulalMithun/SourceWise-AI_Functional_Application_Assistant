"""Sensitive file filtering and secret-pattern redaction before storage or LLM calls."""

import re
from pathlib import PurePosixPath

_SENSITIVE_FILENAMES = {
    ".env",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "credentials.json",
    "service-account.json",
}

_SENSITIVE_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".crt"}

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "PEM_PRIVATE_KEY",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
    ),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b")),
    ("GITHUB_FINE_GRAINED", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b")),
    ("GITLAB_TOKEN", re.compile(r"\bglpat-[A-Za-z0-9\-_]{16,}\b")),
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9\-_]{20,}\b")),
    ("OPENAI_KEY", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9\-_]{20,}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("AUTH_BEARER", re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)[^\s\"'`]+")),
    (
        "DB_URL_CREDS",
        re.compile(
            r"(?i)((?:postgres|postgresql|mysql|mongodb|redis)(?:\+[a-z0-9]+)?://[^:\s/]+:)[^@\s/]+(@)"
        ),
    ),
    (
        "GENERIC_SECRET_ASSIGNMENT",
        re.compile(
            r"(?i)(\b(?:api_?key|secret_?key|access_?token|auth_?token|client_?secret|private_?key|password)\b\s*[:=]\s*['\"])([^'\"]{8,})(['\"])"
        ),
    ),
]


def is_sensitive_file(relative_path: str) -> bool:
    """Return True if a repository path points to an environment, key, or credential file."""
    path = PurePosixPath(relative_path.replace("\\", "/"))
    name = path.name.lower()
    if name in _SENSITIVE_FILENAMES or name.startswith(".env."):
        return True
    return path.suffix.lower() in _SENSITIVE_EXTENSIONS


def redact_secrets(text: str) -> tuple[str, int]:
    """Redact known secret patterns from source text before LLM or snippet storage."""
    redacted = text
    total_hits = 0

    for label, pattern in _SECRET_PATTERNS:
        if label in {"AUTH_BEARER"}:
            redacted, count = pattern.subn(r"\1[REDACTED_TOKEN]", redacted)
        elif label == "DB_URL_CREDS":
            redacted, count = pattern.subn(r"\1[REDACTED_PASSWORD]\2", redacted)
        elif label == "GENERIC_SECRET_ASSIGNMENT":
            redacted, count = pattern.subn(rf"\1[REDACTED_{label}]\3", redacted)
        else:
            redacted, count = pattern.subn(f"[REDACTED_{label}]", redacted)
        total_hits += count

    return redacted, total_hits
