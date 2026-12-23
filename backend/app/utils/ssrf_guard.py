from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.config import get_settings


class SSRFError(ValueError):
    """Raised when a URL fails SSRF validation."""


ALLOWED_SCHEMES = {"http", "https"}
BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
}


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_external_url(url: str, *, resolve_dns: bool = True) -> str:
    """
    Validate user-supplied URLs against SSRF:
    - Only http/https schemes allowed
    - Hostname must be non-empty and not localhost/metadata
    - Literal IPs and DNS-resolved IPs must not fall in private/loopback/link-local/reserved ranges
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise SSRFError("请输入有效的视频链接")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFError("仅支持 http 或 https 协议的外部链接")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise SSRFError("链接缺少有效域名")

    if get_settings().allow_private_network_in_tests:
        return cleaned

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise SSRFError("出于安全限制，禁止访问本地或内网地址")

    # Direct IP literal check
    is_ip_literal = False
    try:
        ipaddress.ip_address(hostname)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        if _is_forbidden_ip(hostname):
            raise SSRFError("出于安全限制，禁止访问保留或私网 IP 地址")
        return cleaned

    if "." not in hostname:
        raise SSRFError("请输入包含完整域名的合法链接")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            for info in infos:
                sockaddr = info[4]
                if sockaddr and _is_forbidden_ip(sockaddr[0]):
                    raise SSRFError("目标域名解析到了受限的内网或保留 IP，已拦截请求")
        except socket.gaierror:
            # DNS resolution may be temporarily unavailable in offline/sandboxed environments;
            # let the downstream HTTP client report a user-friendly connectivity error.
            pass

    return cleaned
