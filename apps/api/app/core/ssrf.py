"""SSRF protection for Git repository URLs and outbound provider HTTP requests."""

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import Settings
from app.core.exceptions import AppError

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}


class SSRFError(AppError):
    """Raised when a URL fails SSRF validation."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=400,
            title="Unsafe Repository URL",
            detail=detail,
            error_type="https://sourcewise.dev/problems/ssrf-blocked",
        )


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP belongs to private, loopback, link-local, or reserved ranges."""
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
        raise SSRFError("Repository host resolves to a restricted or internal network address.")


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
