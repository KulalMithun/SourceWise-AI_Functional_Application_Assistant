"""SSRF protection for Git repository URLs and outbound provider HTTP requests."""

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.core.exceptions import AppError

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}
_LOCALHOST_NAMES = {"localhost", "localhost.localdomain", "127.0.0.1", "::1"}
_NAT64_WELL_KNOWN_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")


class SSRFError(AppError):
    """Raised when a URL fails SSRF validation."""

    def __init__(self, detail: str, *, title: str = "Unsafe External URL") -> None:
        super().__init__(
            status_code=400,
            title=title,
            detail=detail,
            error_type="https://sourcewise.dev/problems/ssrf-blocked",
        )


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP belongs to private, loopback, link-local, or reserved ranges."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_disallowed_ip(ip.ipv4_mapped)
        # RFC 6052 Well-Known NAT64 prefix (64:ff9b::/96) wraps an IPv4 address in the last 32 bits;
        # Python marks it is_reserved=True, so validate the embedded IPv4 address directly.
        if ip in _NAT64_WELL_KNOWN_PREFIX:
            return _is_disallowed_ip(ipaddress.IPv4Address(ip.packed[-4:]))
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_ip_address(ip_str: str) -> None:
    """Validate that a literal IP string is globally routable."""
    ip = ipaddress.ip_address(ip_str)
    if _is_disallowed_ip(ip):
        raise SSRFError("Target host resolves to a restricted or internal network address.")


def validate_llm_base_url(
    url: str,
    settings: Settings,
    *,
    resolve_dns: bool = True,
) -> str:
    """Validate custom LLM or embedding base URL against HTTPS and SSRF constraints."""
    cleaned = url.strip()
    if not cleaned:
        raise SSRFError("Provider base URL is required.", title="Invalid Provider URL")

    parsed = urlparse(cleaned)
    if parsed.username or parsed.password:
        raise SSRFError(
            "Credentials must not be embedded in the provider base URL.",
            title="Invalid Provider URL",
        )
    if not parsed.hostname:
        raise SSRFError(
            "Provider base URL must include a valid hostname.",
            title="Invalid Provider URL",
        )

    host = parsed.hostname.lower().rstrip(".")
    scheme = parsed.scheme.lower()
    is_localhost_host = host in _LOCALHOST_NAMES
    is_docker_host = host == "host.docker.internal"

    if (is_localhost_host or is_docker_host) and settings.allow_local_llm:
        if scheme not in {"http", "https"}:
            raise SSRFError(
                "Local LLM endpoints must use HTTP or HTTPS.",
                title="Invalid Provider URL",
            )
        if resolve_dns:
            try:
                ip = ipaddress.ip_address(host)
                if not ip.is_loopback:
                    raise SSRFError(
                        "Only loopback addresses are permitted when ALLOW_LOCAL_LLM=true.",
                        title="Unsafe Provider URL",
                    )
            except ValueError:
                port = parsed.port or (443 if scheme == "https" else 80)
                try:
                    addr_info = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
                except socket.gaierror as exc:
                    raise SSRFError(f"Could not resolve hostname '{host}'.") from exc
                if is_localhost_host:
                    for entry in addr_info:
                        ip_str = str(entry[4][0]).split("%")[0]
                        ip_obj = ipaddress.ip_address(ip_str)
                        if not ip_obj.is_loopback:
                            raise SSRFError(
                                "Localhost alias resolved to a non-loopback address.",
                                title="Unsafe Provider URL",
                            ) from None
        return cleaned

    if scheme != "https":
        raise SSRFError(
            "Only HTTPS provider base URLs are permitted (set ALLOW_LOCAL_LLM=true for localhost).",
            title="Unsafe Provider URL",
        )

    if resolve_dns:
        port = parsed.port or 443
        resolve_and_validate_host(host, port=port)
    else:
        if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
            raise SSRFError(
                "Local or internal hostnames are not permitted.",
                title="Unsafe Provider URL",
            )
        try:
            ip = ipaddress.ip_address(host)
            if _is_disallowed_ip(ip):
                raise SSRFError(
                    "Private, loopback, or link-local IP addresses are not permitted.",
                    title="Unsafe Provider URL",
                )
        except ValueError:
            pass

    return cleaned


async def _reject_redirect_response(response: httpx.Response) -> None:
    """Block HTTP redirects on provider calls so endpoints cannot bounce to internal hosts."""
    if 300 <= response.status_code < 400:
        raise SSRFError(
            "HTTP redirects from custom LLM endpoints are blocked to prevent SSRF.",
            title="Blocked Redirect",
        )


def build_ssrf_safe_async_http_client(
    *,
    timeout_seconds: float = 60.0,
    base_url: str | None = None,
    settings: Settings | None = None,
) -> httpx.AsyncClient:
    """Create an AsyncClient with redirects disabled for external LLM/embedding HTTP calls."""
    if base_url and settings is not None:
        validate_llm_base_url(base_url, settings, resolve_dns=True)
    return httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=False,
        event_hooks={"response": [_reject_redirect_response]},
    )


def resolve_and_validate_host(hostname: str, port: int = 443) -> list[str]:
    """Resolve DNS for hostname and ensure every returned IP is public."""
    lowered = hostname.lower().rstrip(".")
    if lowered in _BLOCKED_HOSTNAMES or lowered.endswith(".local") or lowered.endswith(".internal"):
        raise SSRFError("Local or internal hostnames are not permitted.")

    # Direct IP literal check first
    try:
        ip = ipaddress.ip_address(lowered)
        if _is_disallowed_ip(ip):
            raise SSRFError("Private or loopback IP addresses are not permitted.")
        return [str(ip)]
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(lowered, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFError(f"Could not resolve repository hostname '{lowered}'.") from exc

    resolved_ips: list[str] = []
    for entry in addr_info:
        sockaddr = entry[4]
        ip_str = str(sockaddr[0]).split("%")[0]
        validate_ip_address(ip_str)
        if ip_str not in resolved_ips:
            resolved_ips.append(ip_str)

    if not resolved_ips:
        raise SSRFError("No valid public IP addresses found for repository host.")
    return resolved_ips


def validate_repo_url(url: str, settings: Settings, *, resolve_dns: bool = True) -> str:
    """Validate repository URL against scheme, host allow-list, and SSRF rules."""
    cleaned = url.strip()
    if not cleaned:
        raise SSRFError("Repository URL is required.")

    # Controlled local fixture support for tests & seeded demos only
    if cleaned.startswith("fixture://"):
        if not settings.allow_local_fixture_repos:
            raise SSRFError("Local fixture repositories are disabled in this environment.")
        fixture_name = cleaned.removeprefix("fixture://").strip("/")
        if (
            not fixture_name
            or ".." in Path(fixture_name).parts
            or "/" in fixture_name
            or "\\" in fixture_name
        ):
            raise SSRFError("Invalid fixture repository identifier.")
        return cleaned

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise SSRFError("Only HTTPS repository URLs are permitted.")
    if parsed.username or parsed.password:
        raise SSRFError("Credentials must not be embedded in the repository URL.")
    if not parsed.hostname:
        raise SSRFError("Repository URL must include a valid hostname.")

    host = parsed.hostname.lower()
    allowed_hosts = settings.allowed_git_hosts_set
    if allowed_hosts and host not in allowed_hosts:
        raise SSRFError(
            f"Host '{host}' is not in ALLOWED_GIT_HOSTS ({', '.join(sorted(allowed_hosts))})."
        )

    if resolve_dns:
        port = parsed.port or 443
        resolve_and_validate_host(host, port=port)

    return cleaned
