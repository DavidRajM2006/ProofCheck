"""LIAR adapter (Wang, 2017, "Liar, Liar Pants on Fire").

Schema of the released `train.tsv`, `valid.tsv`, `test.tsv` (tab-separated, NO header, 14 columns):
  0 id (e.g. "2635.json")          7 party affiliation
  1 label                          8 barely-true count   (speaker credit history)
  2 statement                      9 false count
  3 subject(s), comma-separated   10 half-true count
  4 speaker                       11 mostly-true count
  5 speaker job title             12 pants-on-fire count
  6 state info                    13 context (venue / location of the statement)

Labels are PolitiFact ratings: pants-fire, false, barely-true, half-true, mostly-true, true.
They are stored unchanged in `benchmark_claims.label_original`. LIAR ships NO evidence passages,
so it is not imported into the evidence corpus and cannot be used for retrieval evaluation.

Unlike FEVER, LIAR labels are ratings of a statement by an editorial process. They are not
"supported/refuted by passage" judgements, and they must not be collapsed carelessly into
true/false. `REFERENCE_COARSE_MAPPING` documents one common research mapping, for offline
experiments only; ProofCheck never uses it to judge user claims.

A CSV file with the same 14 columns (comma-separated, optional header row) is also accepted.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import BenchmarkClaim

LIAR_LABELS = ("pants-fire", "false", "barely-true", "half-true", "mostly-true", "true")
LIAR_COLUMNS = (
    "id", "label", "statement", "subjects", "speaker", "speaker_job", "state", "party",
    "barely_true_count", "false_count", "half_true_count", "mostly_true_count", "pants_on_fire_count", "context",
)
DEFAULT_LICENCE = "LIAR dataset (Wang, 2017), PolitiFact-derived; research use - verify terms of the release you downloaded"

# Offline-experiment reference only. Not used anywhere in the live pipeline.
REFERENCE_COARSE_MAPPING = {
    "true": "mostly_accurate", "mostly-true": "mostly_accurate",
    "half-true": "mixed_rating", "barely-true": "mostly_inaccurate",
    "false": "inaccurate", "pants-fire": "inaccurate",
}


def _rows(path: Path):
    delimiter = "\t" if path.suffix.lower() in (".tsv", ".txt") else ","
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL if delimiter == "," else csv.QUOTE_NONE)
        for line_no, row in enumerate(reader, 1):
            if not row or not any(c.strip() for c in row):
                continue
            if line_no == 1 and row[0].strip().lower() == "id":
                continue  # header row in CSV variants
            yield line_no, row


def import_liar(
    db: Session,
    path: Path,
    *,
    split: str,
    licence: str = DEFAULT_LICENCE,
    is_synthetic: bool = False,
) -> dict[str, int]:
    created = skipped = 0
    for line_no, row in _rows(path):
        if len(row) != len(LIAR_COLUMNS):
            raise ValueError(
                f"{path.name}:{line_no}: expected {len(LIAR_COLUMNS)} columns (LIAR schema), got {len(row)}"
            )
        rec = dict(zip(LIAR_COLUMNS, (c.strip() for c in row)))
        if rec["label"] not in LIAR_LABELS:
            raise ValueError(f"{path.name}:{line_no}: unknown LIAR label {rec['label']!r}")
        exists = db.scalar(
            select(BenchmarkClaim.id).where(
                BenchmarkClaim.dataset_name == "liar",
                BenchmarkClaim.dataset_split == split,
                BenchmarkClaim.record_id == rec["id"],
            )
        )
        if exists:
            skipped += 1
            continue
        db.add(
            BenchmarkClaim(
                dataset_name="liar",
                dataset_split=split,
                record_id=rec["id"],
                claim=rec["statement"],
                label_original=rec["label"],
                evidence=None,
                extra={k: rec[k] for k in LIAR_COLUMNS if k not in ("id", "label", "statement")},
                licence=licence,
                source_file=path.name,
                is_synthetic=is_synthetic,
            )
        )
        created += 1
    db.flush()
    return {"created": created, "skipped": skipped}
