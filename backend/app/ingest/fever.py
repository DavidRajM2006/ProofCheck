"""FEVER importer.

Two inputs, with different schemas:

1. Claims JSONL (e.g. `train.jsonl`, `shared_task_dev.jsonl`), one object per line:
   {"id": 75397, "verifiable": "VERIFIABLE", "label": "SUPPORTS" | "REFUTES" | "NOT ENOUGH INFO",
    "claim": "...", "evidence": [[[annotation_id, evidence_id, "Wiki_Page", sentence_id], ...], ...]}
   For NOT ENOUGH INFO, the page/sentence entries are null.

2. Wikipedia pages JSONL (`wiki-pages/wiki-NNN.jsonl`), one object per line:
   {"id": "Page_Title", "text": "...", "lines": "0\\tFirst sentence.\\tlink\\n1\\tSecond sentence.\\n..."}
   Each sentence becomes one evidence passage whose passage_index is the FEVER sentence id.

Benchmark labels are stored in `benchmark_claims` only and are never used to assess user claims.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import BenchmarkClaim
from app.ingest.corpus import SourceInput, store_source

FEVER_LABELS = {"SUPPORTS", "REFUTES", "NOT ENOUGH INFO"}
DEFAULT_LICENCE = (
    "Wikipedia licence terms of the source pages, else CC BY-SA 3.0 (per FEVER license.html); "
    "verify against the release you downloaded"
)

_PTB = {"-LRB-": "(", "-RRB-": ")", "-LSB-": "[", "-RSB-": "]", "-LCB-": "{", "-RCB-": "}", "-COLON-": ":"}


def decode_title(page_id: str) -> str:
    t = page_id
    for k, v in _PTB.items():
        t = t.replace(k, v)
    return t.replace("_", " ")


def decode_sentence(s: str) -> str:
    for k, v in _PTB.items():
        s = s.replace(f" {k} ", f" {v} ").replace(k, v)
    return s.replace("( ", "(").replace(" )", ")").replace(" ,", ",").replace(" .", ".").replace(" 's", "'s")


def parse_wiki_lines(lines: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for raw in lines.split("\n"):
        if not raw.strip():
            continue
        parts = raw.split("\t")
        if not parts[0].isdigit():
            continue
        sentence = parts[1].strip() if len(parts) > 1 else ""
        if sentence:
            out.append((int(parts[0]), decode_sentence(sentence)))
    return out


def import_fever_wiki(
    db: Session,
    path: Path,
    *,
    licence: str = DEFAULT_LICENCE,
    is_synthetic: bool = False,
    split: str = "wiki-pages",
    page_filter: set[str] | None = None,
) -> dict[str, int]:
    created = skipped = 0
    with path.open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            page_id = rec.get("id")
            if not page_id or not isinstance(rec.get("lines"), str):
                raise ValueError(f"{path.name}:{line_no}: expected 'id' and 'lines' fields (FEVER wiki-pages schema)")
            if page_filter is not None and page_id not in page_filter:
                continue
            sentences = parse_wiki_lines(rec["lines"])
            if not sentences:
                continue
            text, spans, indices = "", [], []
            for sid, sent in sentences:
                if text:
                    text += " "
                spans.append((len(text), len(text) + len(sent)))
                indices.append(sid)
                text += sent
            inp = SourceInput(
                origin="dataset",
                title=decode_title(page_id),
                text=text,
                # Real FEVER pages correspond to English Wikipedia titles (2017 snapshot);
                # synthetic sample pages have no URL because they are not real pages.
                url=None if is_synthetic else f"https://en.wikipedia.org/wiki/{page_id}",
                publisher="Wikipedia (FEVER 2017 snapshot)" if not is_synthetic else "Synthetic FEVER-format sample",
                dataset_name="fever",
                dataset_split=split,
                dataset_record_id=page_id,
                licence=licence,
                provenance_note=f"Imported from {path.name}; text is the FEVER pre-processed sentence split.",
                is_synthetic=is_synthetic,
                passage_spans=spans,
                passage_indices=indices,
            )
            # FEVER sentence ids become passage indices so gold evidence can be matched.
            _, was_created = store_source(db, inp)
            created += was_created
            skipped += not was_created
    return {"created": created, "skipped": skipped}


def import_fever_claims(
    db: Session,
    path: Path,
    *,
    split: str,
    licence: str = DEFAULT_LICENCE,
    is_synthetic: bool = False,
    limit: int | None = None,
) -> dict[str, int]:
    created = skipped = 0
    with path.open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            if limit is not None and created + skipped >= limit:
                break
            if not line.strip():
                continue
            rec = json.loads(line)
            if "claim" not in rec or "id" not in rec:
                raise ValueError(f"{path.name}:{line_no}: expected 'id' and 'claim' (FEVER claims schema)")
            label = rec.get("label")
            if label is not None and label not in FEVER_LABELS:
                raise ValueError(f"{path.name}:{line_no}: unknown FEVER label {label!r}")
            rid = str(rec["id"])
            exists = db.scalar(
                select(BenchmarkClaim.id).where(
                    BenchmarkClaim.dataset_name == "fever",
                    BenchmarkClaim.dataset_split == split,
                    BenchmarkClaim.record_id == rid,
                )
            )
            if exists:
                skipped += 1
                continue
            db.add(
                BenchmarkClaim(
                    dataset_name="fever",
                    dataset_split=split,
                    record_id=rid,
                    claim=rec["claim"],
                    label_original=label,
                    evidence=rec.get("evidence"),
                    extra={"verifiable": rec.get("verifiable")},
                    licence=licence,
                    source_file=path.name,
                    is_synthetic=is_synthetic,
                )
            )
            created += 1
    db.flush()
    return {"created": created, "skipped": skipped}


def gold_evidence(evidence: list | None) -> list[set[tuple[str, int]]]:
    """FEVER evidence -> list of evidence sets, each a set of (page_id, sentence_id)."""
    sets: list[set[tuple[str, int]]] = []
    for group in evidence or []:
        s = {(e[2], int(e[3])) for e in group if len(e) >= 4 and e[2] is not None and e[3] is not None}
        if s:
            sets.append(s)
    return sets
