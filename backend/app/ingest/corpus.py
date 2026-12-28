"""Storing evidence sources and chunking them into passages with exact character offsets."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EvidencePassage, Source
from app.pipeline.text import sha256_text, split_sentences

MAX_PASSAGE_CHARS = 450


@dataclass
class SourceInput:
    origin: str
    title: str
    text: str
    url: str | None = None
    publisher: str | None = None
    domain: str | None = None
    published_date: str | None = None
    dataset_name: str | None = None
    dataset_split: str | None = None
    dataset_record_id: str | None = None
    licence: str | None = None
    provenance_note: str | None = None
    search_provider: str | None = None
    is_synthetic: bool = False
    analysis_id: str | None = None  # set for a user's own document; see Source.analysis_id
    # Optional pre-defined passage boundaries (e.g. FEVER sentence lines) as (start, end) offsets.
    passage_spans: list[tuple[int, int]] | None = field(default=None)
    # Optional explicit passage indices (e.g. FEVER sentence ids), parallel to passage_spans.
    passage_indices: list[int] | None = field(default=None)


def chunk_passages(text: str, max_chars: int = MAX_PASSAGE_CHARS) -> list[tuple[int, int]]:
    """Group consecutive sentences into passages of at most ~max_chars; offsets index `text`."""
    spans: list[tuple[int, int]] = []
    cur_start: int | None = None
    cur_end = 0
    for s in split_sentences(text):
        if cur_start is None:
            cur_start, cur_end = s.start, s.end
        elif s.end - cur_start <= max_chars:
            cur_end = s.end
        else:
            spans.append((cur_start, cur_end))
            cur_start, cur_end = s.start, s.end
    if cur_start is not None:
        spans.append((cur_start, cur_end))
    return spans


def source_fingerprint(text: str, url: str | None, record_id: str | None, analysis_id: str | None = None) -> str:
    # The analysis is part of the fingerprint, so the same file in two analyses is stored twice, never shared.
    scope = f"analysis:{analysis_id}\n" if analysis_id else ""
    return sha256_text(f"{scope}{url or ''}\n{record_id or ''}\n{text}")


def store_source(db: Session, inp: SourceInput) -> tuple[Source, bool]:
    """Insert a source and its passages. Returns (source, created). Idempotent by fingerprint."""
    fp = source_fingerprint(inp.text, inp.url, inp.dataset_record_id, inp.analysis_id)
    existing = db.scalar(select(Source).where(Source.sha256 == fp))
    if existing:
        return existing, False
    domain = inp.domain or (urlparse(inp.url).hostname if inp.url else None)
    src = Source(
        origin=inp.origin,
        analysis_id=inp.analysis_id,
        title=inp.title,
        publisher=inp.publisher,
        domain=domain,
        url=inp.url,
        published_date=inp.published_date,
        dataset_name=inp.dataset_name,
        dataset_split=inp.dataset_split,
        dataset_record_id=inp.dataset_record_id,
        licence=inp.licence,
        provenance_note=inp.provenance_note,
        search_provider=inp.search_provider,
        is_synthetic=inp.is_synthetic,
        text=inp.text,
        sha256=fp,
    )
    db.add(src)
    db.flush()
    spans = inp.passage_spans if inp.passage_spans is not None else chunk_passages(inp.text)
    for i, (start, end) in enumerate(spans):
        ptext = inp.text[start:end]
        if not ptext.strip():
            continue
        db.add(
            EvidencePassage(
                source_id=src.id,
                passage_index=inp.passage_indices[i] if inp.passage_indices else i,
                char_start=start,
                char_end=end,
                text=ptext,
                sha256=sha256_text(ptext),
            )
        )
    db.flush()
    return src, True


def import_corpus_jsonl(db: Session, path: Path) -> dict[str, int]:
    """Import the local demo corpus. Each line: {title, text, url?, publisher?, domain?,
    published_date?, licence, provenance_note, is_synthetic}."""
    created = skipped = 0
    with path.open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            for key in ("title", "text", "licence", "provenance_note"):
                if not rec.get(key):
                    raise ValueError(f"{path.name}:{line_no}: missing required field '{key}'")
            _, was_created = store_source(
                db,
                SourceInput(
                    origin="local_corpus",
                    title=rec["title"],
                    text=rec["text"],
                    url=rec.get("url"),
                    publisher=rec.get("publisher"),
                    domain=rec.get("domain"),
                    published_date=rec.get("published_date"),
                    dataset_name=rec.get("dataset_name", "proofcheck-demo-corpus"),
                    dataset_split=rec.get("dataset_split", "demo"),
                    dataset_record_id=rec.get("id"),
                    licence=rec["licence"],
                    provenance_note=rec["provenance_note"],
                    is_synthetic=bool(rec.get("is_synthetic", True)),
                ),
            )
            created += was_created
            skipped += not was_created
    return {"created": created, "skipped": skipped}
