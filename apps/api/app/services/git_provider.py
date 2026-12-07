"""Git provider abstraction (GitHub, GitLab including self-managed, and local fixtures)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import quote, urlparse

import httpx
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.ssrf import validate_repo_url


@dataclass(frozen=True)
class RepoValidationResult:
    """Validated repository metadata returned during the Connect Wizard step."""

    provider: Literal["github", "gitlab"]
    repo_url: str
    default_branch: str
    approx_size_kb: int
    is_private: bool
    latest_commit_sha: str | None
    full_name: str


class GitProvider(Protocol):
    """Protocol for validating repository access, checking commit lag, and building permalinks."""

    async def validate_repository(
        self,
        *,
        provider: Literal["github", "gitlab"],
        repo_url: str,
        token: str | None,
        branch: str | None,
        gitlab_base_url: str | None,
    ) -> RepoValidationResult:
        """Verify read access, resolve default branch, size, and latest commit SHA."""
        ...

    async def count_commits_behind(
        self,
        *,
        provider: Literal["github", "gitlab"],
        repo_url: str,
        token: str | None,
        branch: str,
        analyzed_commit_sha: str,
        gitlab_base_url: str | None,
    ) -> int | None:
        """Return how many commits the remote branch is ahead of analyzed_commit_sha, or None."""
        ...


def build_source_permalink(
    *,
    provider: Literal["github", "gitlab"],
    repo_url: str,
    commit_sha: str,
    file_path: str,
    line_start: int,
    line_end: int,
) -> str | None:
    """Build a deterministic provider web permalink pinned to commit_sha."""
    if repo_url.startswith("fixture://"):
        return None
    cleaned_url = repo_url.rstrip("/").removesuffix(".git")
    cleaned_path = file_path.lstrip("/")
    if provider == "github":
        return f"{cleaned_url}/blob/{commit_sha}/{cleaned_path}#L{line_start}-L{line_end}"
    return f"{cleaned_url}/-/blob/{commit_sha}/{cleaned_path}#L{line_start}-{line_end}"


def _extract_repo_slug(repo_url: str) -> str:
    parsed = urlparse(repo_url)
    path = parsed.path.strip("/").removesuffix(".git")
    if not path or "/" not in path:
        raise AppError(
            status_code=400,
            title="Invalid Repository URL",
            detail="Repository URL must include owner/namespace and repository name.",
        )
    return path


class HttpGitProvider:
    """Live GitHub / GitLab API client with SSRF protection and no redirect leakage."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def validate_repository(
        self,
        *,
        provider: Literal["github", "gitlab"],
        repo_url: str,
        token: str | None,
        branch: str | None,
        gitlab_base_url: str | None,
    ) -> RepoValidationResult:
        validated_url = validate_repo_url(repo_url, self._settings, resolve_dns=True)
        if validated_url.startswith("fixture://"):
            return _validate_fixture_repo(validated_url, branch)

        slug = _extract_repo_slug(validated_url)
        headers: dict[str, str] = {"Accept": "application/json", "User-Agent": "SourceWise/1.0"}

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            if provider == "github":
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                api_url = f"https://api.github.com/repos/{slug}"
                resp = await client.get(api_url, headers=headers)
                if resp.status_code in {401, 403, 404}:
                    raise AppError(
                        status_code=400,
                        title="Repository Access Failed",
                        detail=(
                            f"GitHub returned HTTP {resp.status_code} for '{slug}'. "
                            "Verify the repository URL and that your fine-grained PAT "
                            "has Contents: Read-only scope."
                        ),
                    )
                resp.raise_for_status()
                data = resp.json()
                resolved_branch = branch or str(data.get("default_branch", "main"))
                branch_q = quote(resolved_branch, safe="")
                commit_resp = await client.get(
                    f"https://api.github.com/repos/{slug}/commits/{branch_q}",
                    headers=headers,
                )
                latest_sha = commit_resp.json().get("sha") if commit_resp.is_success else None
                return RepoValidationResult(
                    provider="github",
                    repo_url=validated_url,
                    default_branch=resolved_branch,
                    approx_size_kb=int(data.get("size", 0)),
                    is_private=bool(data.get("private", False)),
                    latest_commit_sha=latest_sha,
                    full_name=str(data.get("full_name", slug)),
                )

            # GitLab (SaaS or self-managed)
            base = (gitlab_base_url or f"https://{urlparse(validated_url).hostname}").rstrip("/")
            validate_repo_url(base, self._settings, resolve_dns=True)
            if token:
                headers["PRIVATE-TOKEN"] = token
            encoded_slug = quote(slug, safe="")
            resp = await client.get(f"{base}/api/v4/projects/{encoded_slug}", headers=headers)
            if resp.status_code in {401, 403, 404}:
                raise AppError(
                    status_code=400,
                    title="Repository Access Failed",
                    detail=(
                        f"GitLab returned HTTP {resp.status_code} for '{slug}'. "
                        "Verify the repository URL and that your token includes "
                        "read_repository and read_api scopes."
                    ),
                )
            resp.raise_for_status()
            data = resp.json()
            resolved_branch = branch or str(data.get("default_branch", "main"))
            branch_q = quote(resolved_branch, safe="")
            commit_resp = await client.get(
                f"{base}/api/v4/projects/{encoded_slug}/repository/commits/{branch_q}",
                headers=headers,
            )
            latest_sha = commit_resp.json().get("id") if commit_resp.is_success else None
            stats = data.get("statistics") or {}
            approx_kb = int(stats.get("repository_size", 0) // 1024)
            return RepoValidationResult(
                provider="gitlab",
                repo_url=validated_url,
                default_branch=resolved_branch,
                approx_size_kb=approx_kb,
                is_private=str(data.get("visibility", "private")) != "public",
                latest_commit_sha=latest_sha,
                full_name=str(data.get("path_with_namespace", slug)),
            )

    async def count_commits_behind(
        self,
        *,
        provider: Literal["github", "gitlab"],
        repo_url: str,
        token: str | None,
        branch: str,
        analyzed_commit_sha: str,
        gitlab_base_url: str | None,
    ) -> int | None:
        if repo_url.startswith("fixture://"):
            return 0
        try:
            validated_url = validate_repo_url(repo_url, self._settings, resolve_dns=True)
            slug = _extract_repo_slug(validated_url)
            headers: dict[str, str] = {"Accept": "application/json", "User-Agent": "SourceWise/1.0"}
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
                if provider == "github":
                    if token:
                        headers["Authorization"] = f"Bearer {token}"
                    branch_q = quote(branch, safe="")
                    compare_url = (
                        f"https://api.github.com/repos/{slug}/compare/"
                        f"{analyzed_commit_sha}...{branch_q}"
                    )
                    resp = await client.get(compare_url, headers=headers)
                    if resp.is_success:
                        return int(resp.json().get("ahead_by", 0))
                    return None
                base = (gitlab_base_url or f"https://{urlparse(validated_url).hostname}").rstrip(
                    "/"
                )
                validate_repo_url(base, self._settings, resolve_dns=True)
                if token:
                    headers["PRIVATE-TOKEN"] = token
                resp = await client.get(
                    f"{base}/api/v4/projects/{quote(slug, safe='')}/repository/compare",
                    params={"from": analyzed_commit_sha, "to": branch},
                    headers=headers,
                )
                if resp.is_success:
                    commits = resp.json().get("commits", [])
                    return len(commits)
        except Exception:
            return None
        return None


def _validate_fixture_repo(fixture_url: str, branch: str | None) -> RepoValidationResult:
    name = fixture_url.removeprefix("fixture://").strip("/")
    repo_root: Path | None = None
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "fixtures" / name
        if candidate.exists() and candidate.is_dir():
            repo_root = candidate
            break
    if repo_root is None:
        raise AppError(
            status_code=404,
            title="Fixture Repository Not Found",
            detail=f"Fixture repository '{name}' does not exist.",
        )
    total_bytes = sum(p.stat().st_size for p in repo_root.rglob("*") if p.is_file())
    return RepoValidationResult(
        provider="github",
        repo_url=fixture_url,
        default_branch=branch or "main",
        approx_size_kb=max(1, total_bytes // 1024),
        is_private=True,
        latest_commit_sha="fixture0001",
        full_name=f"fixtures/{name}",
    )
