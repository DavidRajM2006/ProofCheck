"""Convert untrusted HTML or uploaded files to plain text. ProofCheck never renders user HTML."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

_DROP = {"script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "math", "head", "nav", "footer", "form"}
_BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "blockquote", "pre", "header"}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0
        self.title: str | None = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _DROP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _DROP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title and self.title is None:
            self.title = data.strip()[:300] or None
            return
        if not self._skip:
            self.parts.append(data)


def clean_text(text: str) -> str:
    text = _CTRL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [" ".join(line.split()) for line in text.split("\n")]
    out, blank = [], False
    for line in lines:
        if not line:
            if not blank and out:
                out.append("")
            blank = True
        else:
            out.append(line)
            blank = False
    return "\n".join(out).strip()


def html_to_text(raw: str) -> tuple[str, str | None]:
    """Returns (plain text, <title>). Scripts, styles and markup are discarded."""
    p = _TextExtractor()
    try:
        p.feed(raw)
        p.close()
    except Exception:  # malformed markup: fall back to tag stripping
        return clean_text(html.unescape(re.sub(r"<[^>]+>", " ", raw))), None
    return clean_text("".join(p.parts)), p.title


ALLOWED_UPLOAD_TYPES = {".txt": "text/plain", ".md": "text/markdown", ".html": "text/html", ".htm": "text/html"}


class UploadError(ValueError):
    pass


def parse_upload(filename: str, data: bytes, max_bytes: int) -> str:
    """Safely decode an uploaded file. Only plain text, Markdown and HTML are accepted."""
    if len(data) > max_bytes:
        raise UploadError(f"file exceeds {max_bytes} bytes")
    name = (filename or "").lower()
    ext = next((e for e in ALLOWED_UPLOAD_TYPES if name.endswith(e)), None)
    if ext is None:
        raise UploadError("unsupported file type; upload .txt, .md or .html")
    if b"\x00" in data[:4096]:
        raise UploadError("file looks binary")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise UploadError("file must be UTF-8 text") from e
    if ext in (".html", ".htm"):
        return html_to_text(text)[0]
    return clean_text(text)
