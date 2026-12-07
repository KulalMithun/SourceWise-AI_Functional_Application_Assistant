"""Unit tests for SSRF protection on repository URLs and DNS resolution."""

import socket

import pytest
from app.core.config import Settings
from app.core.ssrf import SSRFError, validate_repo_url


def test_blocks_http_and_file_schemes(test_settings: Settings) -> None:
    with pytest.raises(SSRFError, match="HTTPS"):
        validate_repo_url("http://github.com/org/repo", test_settings, resolve_dns=False)
    with pytest.raises(SSRFError, match="HTTPS"):
        validate_repo_url("file:///etc/passwd", test_settings, resolve_dns=False)


def test_blocks_embedded_credentials(test_settings: Settings) -> None:
    with pytest.raises(SSRFError, match="Credentials"):
        validate_repo_url("https://user:pass@github.com/org/repo", test_settings, resolve_dns=False)


def test_blocks_unlisted_host(test_settings: Settings) -> None:
    with pytest.raises(SSRFError, match="ALLOWED_GIT_HOSTS"):
        validate_repo_url("https://evil.example.com/org/repo", test_settings, resolve_dns=False)


def test_blocks_private_dns_resolution(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings
) -> None:
    def fake_getaddrinfo(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(SSRFError, match="restricted or internal"):
        validate_repo_url("https://github.com/org/repo", test_settings, resolve_dns=True)


def test_allows_public_dns_and_self_managed_gitlab(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Settings(
        app_env="test",
        allowed_git_hosts="github.com,git.internal-corp.com",
    )

    def fake_getaddrinfo(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("140.82.121.4", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert (
        validate_repo_url("https://git.internal-corp.com/team/erp", cfg, resolve_dns=True)
        == "https://git.internal-corp.com/team/erp"
    )


def test_fixture_scheme_respects_setting() -> None:
    disabled = Settings(app_env="test", allow_local_fixture_repos=False)
    with pytest.raises(SSRFError):
        validate_repo_url("fixture://erp_sample", disabled, resolve_dns=False)

    enabled = Settings(app_env="test", allow_local_fixture_repos=True)
    assert (
        validate_repo_url("fixture://erp_sample", enabled, resolve_dns=False)
        == "fixture://erp_sample"
    )
    with pytest.raises(SSRFError):
        validate_repo_url("fixture://../secret", enabled, resolve_dns=False)
