"""Safe shallow repository cloning with disabled hooks, symlinks off, and cleanup."""

import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.ssrf import validate_repo_url


@dataclass(frozen=True)
class ClonedWorkspace:
    """Isolated temporary directory containing a checked-out commit."""

    root_dir: Path
    commit_sha: str
    is_empty: bool


def safe_resolve_child(root_dir: Path, relative_path: str) -> Path:
    """Resolve a path inside root_dir and reject any directory traversal escape."""
    root_resolved = root_dir.resolve()
    candidate = (root_resolved / relative_path).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise AppError(
            status_code=400,
            title="Path Traversal Blocked",
            detail="Attempted path traversal outside repository workspace.",
        )
    return candidate


def _inject_token_for_git(repo_url: str, token: str | None) -> str:
    if not token:
        return repo_url
    parsed = urlparse(repo_url)
    # Use x-access-token / oauth2 generic user so token never touches git config or disk
    user = "oauth2" if "gitlab" in (parsed.hostname or "").lower() else "x-access-token"
    netloc = f"{user}:{token}@{parsed.hostname}"
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    return urlunparse((parsed.scheme, netloc, parsed.path, "", "", ""))


def _scrub_token_from_text(text: str, token: str | None) -> str:
    if not token:
        return text
    return text.replace(token, "[REDACTED_TOKEN]")


def _resolve_fixture_dir(fixture_name: str) -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "fixtures" / fixture_name
        if candidate.exists() and candidate.is_dir():
            return candidate
    raise AppError(
        status_code=404,
        title="Fixture Repository Missing",
        detail=f"Fixture '{fixture_name}' was not found.",
    )


def _compute_fixture_commit_sha(repo_dir: Path) -> str:
    """Compute a stable 40-char lowercase hex commit-like digest for a local fixture tree."""
    hasher = hashlib.sha256()
    for path in sorted(repo_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_dir).as_posix()
        if "/__pycache__/" in f"/{rel}/" or rel.endswith(".pyc"):
            continue
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()[:40]


@contextmanager
def clone_repository_safely(
    *,
    repo_url: str,
    branch: str,
    token: str | None,
    settings: Settings,
) -> Iterator[ClonedWorkspace]:
    """Shallow-clone a repository into an isolated temp directory and always delete it on exit."""
    validated_url = validate_repo_url(repo_url, settings, resolve_dns=True)
    tmp_base = Path(tempfile.mkdtemp(prefix="sourcewise_clone_"))
    repo_dir = tmp_base / "repo"

    try:
        if validated_url.startswith("fixture://"):
            fixture_name = validated_url.removeprefix("fixture://").strip("/")
            src_dir = _resolve_fixture_dir(fixture_name)
            shutil.copytree(src_dir, repo_dir, symlinks=False)
            commit_sha = _compute_fixture_commit_sha(repo_dir)
            is_empty = not any(p.is_file() for p in repo_dir.rglob("*"))
            yield ClonedWorkspace(root_dir=repo_dir, commit_sha=commit_sha, is_empty=is_empty)
            return

        clone_url = _inject_token_for_git(validated_url, token)
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_LFS_SKIP_SMUDGE"] = "1"

        null_hooks = "NUL" if os.name == "nt" else "/dev/null"
        cmd = [
            "git",
            "-c",
            "core.longpaths=true",
            "-c",
            "core.symlinks=false",
            "-c",
            f"core.hooksPath={null_hooks}",
            "clone",
            "--depth",
            "1",
            "--single-branch",
            "--branch",
            branch,
            "--no-recurse-submodules",
            clone_url,
            str(repo_dir),
        ]
        try:
            proc = subprocess.run(  # noqa: S603
                cmd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=settings.ingestion_clone_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError(
                status_code=504,
                title="Repository Clone Timed Out",
                detail=(
                    f"Cloning exceeded the {settings.ingestion_clone_timeout_seconds}s timeout."
                ),
            ) from exc

        if proc.returncode != 0:
            err_msg = _scrub_token_from_text(proc.stderr.strip(), token)
            raise AppError(
                status_code=400,
                title="Repository Clone Failed",
                detail=f"Could not clone branch '{branch}': {err_msg[:300]}",
            )

        sha_proc = subprocess.run(  # noqa: S603
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        commit_sha = sha_proc.stdout.strip() if sha_proc.returncode == 0 else "unknown"
        has_files = any(p.is_file() and ".git" not in p.parts for p in repo_dir.rglob("*"))
        yield ClonedWorkspace(root_dir=repo_dir, commit_sha=commit_sha, is_empty=not has_files)
    finally:

        def _handle_readonly(func: Callable[..., object], path: str, _exc: BaseException) -> None:
            os.chmod(path, stat.S_IWRITE)
            func(path)

        shutil.rmtree(tmp_base, onexc=_handle_readonly)
