"""SSRF-resistant URL fetching for optional article ingestion.

Controls:
- only http/https, default ports 80/443 only, no credentials in URL;
- the host is resolved and EVERY resolved address must be globally routable
  (private, loopback, link-local, multicast, reserved, CGNAT and metadata ranges are blocked);
- redirects are followed manually (max N), and each hop is re-validated;
- connect/read timeouts and a hard response-size cap; only text/html and text/plain accepted.

Known limitation: the address is validated before httpx connects, so a DNS answer that changes
between check and connect (DNS rebinding) is not fully prevented. See docs/limitations.md."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.security.sanitize import clean_text, html_to_text


class UnsafeURLError(ValueError):
    pass


class FetchError(RuntimeError):
    pass


@dataclass
class FetchedPage:
    requested_url: str
    final_url: str
    title: str | None
    text: str
    content_type: str


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise UnsafeURLError(f"cannot resolve host '{host}'") from e
    return list({i[4][0] for i in infos})


def _ip_allowed(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_loopback or addr.is_link_local)


def validate_url(url: str, resolver: Resolver = system_resolver) -> str:
    if len(url) > 2048:
        raise UnsafeURLError("URL too long")
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError("only http and https URLs are allowed")
    if parts.username or parts.password:
        raise UnsafeURLError("credentials in URLs are not allowed")
    host = parts.hostname
    if not host:
        raise UnsafeURLError("URL has no host")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in (80, 443):
        raise UnsafeURLError("only ports 80 and 443 are allowed")
    if host.lower() in ("localhost",) or host.lower().endswith((".localhost", ".local", ".internal")):
        raise UnsafeURLError("local hostnames are not allowed")
    try:
        ipaddress.ip_address(host)
        addrs = [host]
    except ValueError:
        addrs = resolver(host, port)
    if not addrs:
        raise UnsafeURLError("host did not resolve")
    for a in addrs:
        if not _ip_allowed(a):
            raise UnsafeURLError("host resolves to a private or reserved address")
    return url.strip()


def fetch_url(
    url: str,
    *,
    timeout_s: float,
    max_bytes: int,
    max_redirects: int,
    resolver: Resolver = system_resolver,
    transport: httpx.BaseTransport | None = None,
) -> FetchedPage:
    current = validate_url(url, resolver)
    headers = {"User-Agent": "ProofCheck/0.1 (claim-evidence MVP)", "Accept": "text/html,text/plain"}
    timeout = httpx.Timeout(timeout_s, connect=min(timeout_s, 5.0))
    with httpx.Client(follow_redirects=False, timeout=timeout, transport=transport, headers=headers) as client:
        for _ in range(max_redirects + 1):
            try:
                with client.stream("GET", current) as resp:
                    if resp.is_redirect:
                        loc = resp.headers.get("location")
                        if not loc:
                            raise FetchError("redirect without location")
                        current = validate_url(urljoin(current, loc), resolver)
                        continue
                    if resp.status_code != 200:
                        raise FetchError(f"page returned HTTP {resp.status_code}")
                    ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    if ctype not in ("text/html", "text/plain", "application/xhtml+xml"):
                        raise FetchError(f"unsupported content type '{ctype or 'unknown'}'")
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise FetchError("page is larger than the size limit")
                    buf = bytearray()
                    for chunk in resp.iter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise FetchError("page is larger than the size limit")
                    raw = bytes(buf).decode(resp.encoding or "utf-8", errors="replace")
            except httpx.TimeoutException as e:
                raise FetchError("page timed out") from e
            except httpx.HTTPError as e:
                raise FetchError(f"page could not be fetched ({type(e).__name__})") from e
            if ctype == "text/plain":
                text, title = clean_text(raw), None
            else:
                text, title = html_to_text(raw)
            if not text:
                raise FetchError("page contained no readable text")
            return FetchedPage(url, current, title, text, ctype)
    raise FetchError("too many redirects")
