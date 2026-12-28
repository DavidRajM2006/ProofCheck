"""Idempotently load the no-download demo corpus into the configured database."""

from __future__ import annotations

from app.config import get_settings
from app.db.session import session_factory
from app.ingest.corpus import import_corpus_jsonl


def main() -> None:
    path = get_settings().data_dir / "corpus" / "demo_corpus.jsonl"
    with session_factory()() as db:
        result = import_corpus_jsonl(db, path)
        db.commit()
    print(f"demo corpus: {result}")


if __name__ == "__main__":
    main()
