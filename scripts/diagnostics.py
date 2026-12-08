"""Collect and sanitize SourceWise environment, service health, and recent container logs."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
_SERVICES = ("postgres", "redis", "migrate", "api", "worker", "web")

_SANITIZE_RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(
            r"<untrusted_repo_data[^>]*>[\s\S]*?</untrusted_repo_data>",
            re.IGNORECASE,
        ),
        "[REDACTED_REPO_CONTENT]",
    ),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"), "[REDACTED_GITHUB_PAT]"),
    (re.compile(r"\bglpat-[A-Za-z0-9\-_]{16,}\b"), "[REDACTED_GITLAB_TOKEN]"),
    (re.compile(r"\bsk-ant-[A-Za-z0-9\-_]{20,}\b"), "[REDACTED_ANTHROPIC_KEY]"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    (
        re.compile(r"\beyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]+\b"),
        "[REDACTED_JWT]",
    ),
    (
        re.compile(r"(?i)(Authorization\s*:\s*(?:Bearer|Basic)\s+)[^\s\"'`]+"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(?i)(Cookie\s*:\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)((?:https?|postgres|postgresql|mysql|mongodb|redis)(?:\+[a-z0-9]+)?://[^:\s/]+:)[^@\s/]+(@)"
        ),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(
            r"(?i)(\b(?:api_?key|secret_?key|access_?token|refresh_?token|auth_?token|client_?secret|private_?key|password|token_encryption_key|jwt_secret_key)\b\s*[:=]\s*['\"]?)([^'\"\s,}]{6,})(['\"]?)"
        ),
        r"\1[REDACTED]\3",
    ),
    (
        re.compile(
            r"(?i)(\"(?:quoted_snippet|content|code_content|snippet|repo_url|encrypted_token)\"\s*:\s*\")(?:[^\"\\]|\\.)*(\")"
        ),
        r"\1[REDACTED_REPO_CONTENT]\2",
    ),
    (
        re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
]


def sanitize_diagnostics_text(text: str) -> str:
    """Remove tokens, API keys, URL credentials, emails, and repository content from logs."""
    cleaned = text
    for pattern, replacement in _SANITIZE_RULES:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _run_cmd(args: list[str], cwd: Path | None = None, timeout: int = 10) -> str:
    try:
        proc = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        return (
            out
            if proc.returncode == 0
            else f"unavailable (exit {proc.returncode}): {out}"
        )
    except FileNotFoundError:
        return "not installed"
    except Exception as exc:
        return f"error: {exc}"


def _fetch_json(url: str) -> str:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:  # noqa: S310
            body = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(body)
            return json.dumps(parsed, indent=2)
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}"
    except Exception as exc:
        return f"unreachable ({exc})"


def collect_diagnostics(api_base_url: str | None = None) -> str:
    """Build a sanitized diagnostics report safe to attach to bug reports."""
    base = (
        api_base_url
        or os.environ.get("NEXT_PUBLIC_API_BASE_URL")
        or "http://localhost:8000/api/v1"
    ).rstrip("/")

    lines: list[str] = [
        "SourceWise Diagnostics Report",
        f"Generated UTC: {datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
        "## Runtime Environment",
        f"OS: {platform.platform()}",
        f"Architecture: {platform.machine()}",
        f"Python: {sys.version.split()[0]}",
        f"Node: {_run_cmd(['node', '--version'])}",
        f"Docker: {_run_cmd(['docker', '--version'])}",
        f"Docker Compose: {_run_cmd(['docker', 'compose', 'version'])}",
        "",
        "## Service Health & Version",
        f"API Base: {base}",
        "healthz:",
        _fetch_json(f"{base}/healthz"),
        "version:",
        _fetch_json(f"{base}/version"),
        "",
        "## Recent Container Logs (last 200 lines per service)",
    ]

    ps_out = _run_cmd(
        ["docker", "compose", "ps", "--services"], cwd=_ROOT_DIR, timeout=8
    )
    running_services = [
        s.strip() for s in ps_out.splitlines() if s.strip() in _SERVICES
    ]
    if not running_services:
        lines.append(
            "Docker Compose containers are not running or Docker is unavailable."
        )
    else:
        for svc in running_services:
            lines.append(f"### Service: {svc}")
            svc_logs = _run_cmd(
                ["docker", "compose", "logs", "--no-color", "--tail=200", svc],
                cwd=_ROOT_DIR,
                timeout=15,
            )
            lines.append(svc_logs or "(no output)")

    raw_report = "\n".join(lines)
    return sanitize_diagnostics_text(raw_report)


def main() -> None:
    print(collect_diagnostics())


if __name__ == "__main__":
    main()
