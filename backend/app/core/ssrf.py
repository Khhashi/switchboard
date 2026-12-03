"""SSRF protection for user-configured HTTP endpoints.

Only https URLs whose host resolves exclusively to public IP addresses are allowed. The
connection is pinned to the validated IP so a second DNS lookup cannot be rebound to an
internal address, and redirects are never followed.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURL(ValueError):
    pass


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified or not ip.is_global
    )


def validate_base_url(url: str, *, allow_http: bool = False) -> str:
    """Validate a configured base URL (no network access). Returns the normalised URL."""
    parts = urlsplit(url.strip())
    if parts.scheme not in (("https", "http") if allow_http else ("https",)):
        raise UnsafeURL("Only https:// URLs are allowed")
    if not parts.hostname or parts.username or parts.password:
        raise UnsafeURL("URL must have a host and no embedded credentials")
    if parts.query or parts.fragment:
        raise UnsafeURL("Base URL must not contain a query or fragment")
    host = parts.hostname.lower()
    if host in {"localhost"} or host.endswith((".local", ".internal", ".localhost")):
        raise UnsafeURL("Internal hostnames are not allowed")
    try:
        literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(host)
    except ValueError:
        literal = None  # a hostname, checked again at request time by resolve_public()
    if literal is not None and not _is_public(literal):
        raise UnsafeURL("Private, loopback and link-local addresses are not allowed")
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}{parts.path.rstrip('/')}"


def validate_webhook_url(url: str) -> str:
    """Validate a notification webhook URL. Like a base URL, but a query string is allowed
    (some services, such as Microsoft Teams workflows, put a signature there)."""
    url = url.strip()
    if len(url) > 2000:
        raise UnsafeURL("URL is too long")
    parts = urlsplit(url)
    if parts.fragment:
        raise UnsafeURL("URL must not contain a fragment")
    origin = validate_base_url(f"{parts.scheme}://{parts.netloc}")
    return f"{origin}{parts.path}" + (f"?{parts.query}" if parts.query else "")


def resolve_public(host: str, port: int) -> str:
    """Resolve host and return one IP, refusing if ANY resolved address is non-public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURL(f"Could not resolve {host}") from exc
    ips = {str(info[4][0]) for info in infos}
    if not ips:
        raise UnsafeURL(f"Could not resolve {host}")
    for ip in ips:
        if not _is_public(ipaddress.ip_address(ip.split("%")[0])):
            raise UnsafeURL(f"{host} resolves to a non-public address")
    return sorted(ips)[0]


def pinned_target(url: str) -> tuple[str, dict[str, str], dict[str, str]]:
    """For an already validated https URL: resolve the host to a public IP and return
    (url pointing at that IP, extra headers, httpx extensions) so the request connects to
    exactly the address that was checked. TLS still verifies the real hostname (SNI)."""
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or 443
    ip = resolve_public(host, port)
    netloc = f"[{ip}]" if ":" in ip else ip
    target = f"https://{netloc}:{port}{parts.path}" + (f"?{parts.query}" if parts.query else "")
    return target, {"Host": host if port == 443 else f"{host}:{port}"}, {"sni_hostname": host}
