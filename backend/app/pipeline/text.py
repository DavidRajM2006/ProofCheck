"""Small, transparent text utilities shared by extraction, retrieval and stance assessment."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

STOPWORDS = frozenset(
    """a an the and or but if of at by for with about against between into through during
    before after above below to from up down in out on off over under again further then once
    here there when where why how all any both each few more most other some such no nor only
    own same so than too very s t can will just don should now is are was were be been being
    have has had having do does did doing it its itself this that these those i me my we our
    you your he him his she her they them their what which who whom as also""".split()
)

# Negation is a stance signal, so it must never be dropped as a stopword.
NEGATIONS = frozenset({"not", "no", "never", "none", "neither", "nor", "cannot", "without", "n't"})

_TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[a-z]+)?|\d+(?:[.,]\d+)*")
_NUMBER_RE = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def stem(token: str) -> str:
    """Deliberately light suffix stripping (no external dependency, easy to reason about)."""
    if token.isdigit() or len(token) <= 3:
        return token
    for suffix, min_len in (("ies", 5), ("ing", 6), ("ed", 5), ("es", 5), ("s", 4)):
        if token.endswith(suffix) and len(token) >= min_len:
            if suffix == "ies":
                return token[:-3] + "y"
            if suffix == "s" and token.endswith("ss"):
                return token
            return token[: -len(suffix)]
    return token


def raw_tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text.replace("\u2019", "'"))]


def content_tokens(text: str) -> list[str]:
    """Lowercased, stemmed tokens without stopwords. Numbers are normalised (commas removed)."""
    out: list[str] = []
    for tok in raw_tokens(text):
        if tok in STOPWORDS:
            continue
        if tok[0].isdigit():
            out.append(tok.replace(",", ""))
        else:
            out.append(stem(tok.split("'")[0]))
    return [t for t in out if t]


def numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", "") for m in _NUMBER_RE.finditer(text)}


def has_negation(text: str) -> bool:
    toks = raw_tokens(text)
    return any(t in NEGATIONS or t.endswith("n't") for t in toks)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


_ABBREVIATIONS = (
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "u.s", "u.k",
    "inc", "ltd", "co", "corp", "no", "fig", "approx", "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec", "mt",
)
_SENT_END_RE = re.compile(r"[.!?]+[\"')\]]*\s+")


def split_sentences(text: str) -> list[Span]:
    """Split text into sentence spans with exact character offsets into `text`."""
    spans: list[Span] = []
    start = 0
    for m in _SENT_END_RE.finditer(text):
        end = m.end()
        words = text[start : m.start()].split()
        before = words[-1].lower().strip("(\"'") if words else ""
        if text[m.start()] == "." and (before in _ABBREVIATIONS or (len(before) == 1 and before.isalpha())):
            continue
        nxt = text[end : end + 1]
        if nxt and nxt.islower():
            continue
        _append_span(spans, text, start, m.end())
        start = end
    _append_span(spans, text, start, len(text))
    return spans


def _append_span(spans: list[Span], text: str, start: int, end: int) -> None:
    chunk = text[start:end]
    lead = len(chunk) - len(chunk.lstrip())
    trail = len(chunk) - len(chunk.rstrip())
    s, e = start + lead, end - trail
    if e > s:
        spans.append(Span(s, e, text[s:e]))
