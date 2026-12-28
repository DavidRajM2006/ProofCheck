"""SSRF protections and safe parsing."""

from __future__ import annotations

import httpx
import pytest

from app.security.sanitize import UploadError, html_to_text, parse_upload
from app.security.url_fetch import FetchError, UnsafeURLError, fetch_url, validate_url


def public(host, port):
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "gopher://example.com",
        "http://localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://user:pass@example.com/",
        "http://example.com:8080/",
        "http://printer.local/",
    ],
)
def test_blocked_urls(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url, resolver=public)


def test_hostname_resolving_to_private_ip_blocked():
    with pytest.raises(UnsafeURLError):
        validate_url("https://evil.example/", resolver=lambda h, p: ["93.184.216.34", "10.1.2.3"])


def test_public_url_allowed():
    assert validate_url("https://example.com/article", resolver=public) == "https://example.com/article"


def _transport(handler):
    return httpx.MockTransport(handler)


def test_fetch_extracts_text_and_strips_scripts():
    def handler(req):
        return httpx.Response(200, headers={"content-type": "text/html"},
                              text="<html><head><title>T</title><script>alert(1)</script></head><body><p>Mars has two moons.</p></body></html>")

    page = fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public, transport=_transport(handler))
    assert page.text == "Mars has two moons." and page.title == "T"


def test_redirect_to_private_address_blocked():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})

    with pytest.raises(UnsafeURLError):
        fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public, transport=_transport(handler))


def test_too_many_redirects():
    def handler(req):
        return httpx.Response(302, headers={"location": "https://example.com/loop"})

    with pytest.raises(FetchError, match="redirects"):
        fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public, transport=_transport(handler))


def test_size_limit_enforced():
    def handler(req):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<p>" + b"a" * 50_000 + b"</p>")

    with pytest.raises(FetchError, match="size limit"):
        fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public, transport=_transport(handler))


def test_non_text_content_rejected():
    def handler(req):
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    with pytest.raises(FetchError, match="content type"):
        fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public, transport=_transport(handler))


def test_http_error_status_is_safe_failure():
    with pytest.raises(FetchError, match="403"):
        fetch_url("https://example.com/a", timeout_s=2, max_bytes=10_000, max_redirects=2, resolver=public,
                  transport=_transport(lambda r: httpx.Response(403)))


def test_html_to_text_drops_dangerous_markup():
    text, _ = html_to_text('<div onclick="x()">Hello<iframe src="evil"></iframe><style>p{}</style> <b>world</b></div>')
    assert text == "Hello world"


def test_upload_rejects_binary_and_unknown_types():
    with pytest.raises(UploadError):
        parse_upload("x.exe", b"MZ", 1000)
    with pytest.raises(UploadError):
        parse_upload("x.txt", b"ab\x00cd", 1000)
    with pytest.raises(UploadError):
        parse_upload("x.txt", b"a" * 2000, 1000)
    with pytest.raises(UploadError):
        parse_upload("x.txt", b"\xff\xfe\xfa", 1000)


def test_upload_html_is_sanitized():
    assert parse_upload("a.html", b"<script>bad()</script><p>Mars has two moons.</p>", 1000) == "Mars has two moons."
