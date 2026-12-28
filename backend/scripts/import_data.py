"""Dataset import CLI.

Examples (run from backend/):
  python -m scripts.import_data corpus       ../data/corpus/demo_corpus.jsonl
  python -m scripts.import_data fever-wiki   ../data/samples/fever/wiki-pages-sample.jsonl --synthetic
  python -m scripts.import_data fever-claims ../data/samples/fever/claims-sample.jsonl --split sample --synthetic
  python -m scripts.import_data liar         ../data/samples/liar/liar-sample.tsv --split sample --synthetic
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.db.models import AuditEvent
from app.db.session import session_factory
from app.ingest.corpus import import_corpus_jsonl
from app.ingest.fever import import_fever_claims, import_fever_wiki
from app.ingest.liar import import_liar
from app.pipeline.retrieval import LocalBM25Retriever


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", choices=["corpus", "fever-wiki", "fever-claims", "liar"])
    ap.add_argument("path", type=Path)
    ap.add_argument("--split", default="unspecified", help="dataset split name, e.g. train/dev/test")
    ap.add_argument("--licence", default=None, help="override the licence/provenance string")
    ap.add_argument("--synthetic", action="store_true", help="mark records as synthetic samples")
    ap.add_argument("--limit", type=int, default=None, help="fever-claims only: max records")
    args = ap.parse_args(argv)
    if not args.path.exists():
        raise SystemExit(f"file not found: {args.path}")

    kw = {"licence": args.licence} if args.licence else {}
    with session_factory()() as db:
        if args.kind == "corpus":
            result = import_corpus_jsonl(db, args.path)
        elif args.kind == "fever-wiki":
            result = import_fever_wiki(db, args.path, is_synthetic=args.synthetic, **kw)
        elif args.kind == "fever-claims":
            result = import_fever_claims(db, args.path, split=args.split, is_synthetic=args.synthetic, limit=args.limit, **kw)
        else:
            result = import_liar(db, args.path, split=args.split, is_synthetic=args.synthetic, **kw)
        db.add(AuditEvent(event_type="dataset_import", payload={"kind": args.kind, "file": args.path.name, "split": args.split, **result}))
        db.commit()
    LocalBM25Retriever.invalidate()
    print(f"{args.kind}: {result}")


if __name__ == "__main__":
    main()
