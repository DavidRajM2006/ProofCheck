"""Claim extraction with schema validation, provider fallback and source-offset recovery."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.providers.llm import LLMProvider, LocalRuleProvider, ProviderError
from app.schemas.llm import ClaimExtractionResult

log = logging.getLogger(__name__)


@dataclass
class ExtractedWithOffsets:
    text: str
    source_span: str
    doc_start: int | None
    doc_end: int | None


def locate_span(doc: str, span: str, search_from: int = 0) -> tuple[int, int] | None:
    """Find `span` in `doc` exactly, or modulo whitespace. Returns offsets into `doc`."""
    idx = doc.find(span, search_from)
    if idx < 0:
        idx = doc.find(span)
    if idx >= 0:
        return idx, idx + len(span)
    words = span.split()
    if not words:
        return None
    pattern = re.compile(r"\s+".join(re.escape(w) for w in words))
    m = pattern.search(doc, search_from) or pattern.search(doc)
    return (m.start(), m.end()) if m else None


def extract_claims(
    doc: str, llm: LLMProvider, max_claims: int
) -> tuple[list[ExtractedWithOffsets], str, list[str]]:
    """Returns (claims, provider name, notices)."""
    notices: list[str] = []
    provider = llm
    try:
        result: ClaimExtractionResult = llm.extract_claims(doc, max_claims)
    except (ProviderError, ValueError) as e:
        log.warning("claim extraction via %s failed (%s); falling back to local rules", llm.name, e)
        notices.append("The configured language model was unavailable; claims were extracted with local rules.")
        provider = LocalRuleProvider()
        result = provider.extract_claims(doc, max_claims)

    out: list[ExtractedWithOffsets] = []
    cursor = 0
    unlocated = 0
    seen: set[str] = set()
    for c in result.claims[:max_claims]:
        key = c.text.lower()
        if key in seen:
            continue
        seen.add(key)
        loc = locate_span(doc, c.source_span, cursor)
        if loc:
            cursor = loc[0]
        else:
            unlocated += 1
        out.append(ExtractedWithOffsets(c.text, c.source_span, loc[0] if loc else None, loc[1] if loc else None))
    if unlocated:
        notices.append(f"{unlocated} extracted claim(s) could not be matched to an exact location in the text.")
    if len(result.claims) >= max_claims:
        notices.append(f"Only the first {max_claims} claims were extracted (limit).")
    return out, provider.name, notices
