"""FEVER and LIAR importers: schemas differ and labels are preserved, not collapsed."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.models import BenchmarkClaim, Source
from app.ingest.fever import gold_evidence, import_fever_claims, import_fever_wiki, parse_wiki_lines
from app.ingest.liar import LIAR_LABELS, import_liar

from .conftest import DATA

FEVER = DATA / "samples" / "fever"
LIAR = DATA / "samples" / "liar" / "liar-sample.tsv"


def test_fever_wiki_import_uses_sentence_ids_and_offsets(db):
    r = import_fever_wiki(db, FEVER / "wiki-pages-sample.jsonl", is_synthetic=True)
    assert r == {"created": 6, "skipped": 0}
    src = db.scalar(select(Source).where(Source.dataset_record_id == "Ana_Kerrow"))
    assert src.dataset_name == "fever" and src.is_synthetic and src.url is None and src.licence
    assert [p.passage_index for p in src.passages] == [0, 1, 2, 3]
    for p in src.passages:
        assert src.text[p.char_start : p.char_end] == p.text
    assert src.passages[2].text == "She discovered the comet Kerrow-1 in 1903."
    assert import_fever_wiki(db, FEVER / "wiki-pages-sample.jsonl", is_synthetic=True) == {"created": 0, "skipped": 6}


def test_fever_claims_keep_original_labels(db):
    r = import_fever_claims(db, FEVER / "claims-sample.jsonl", split="sample", is_synthetic=True)
    assert r["created"] == 18
    labels = {c.label_original for c in db.scalars(select(BenchmarkClaim)).all()}
    assert labels == {"SUPPORTS", "REFUTES", "NOT ENOUGH INFO"}
    c = db.scalar(select(BenchmarkClaim).where(BenchmarkClaim.record_id == "1"))
    assert c.dataset_name == "fever" and c.dataset_split == "sample" and c.source_file == "claims-sample.jsonl"
    assert gold_evidence(c.evidence) == [{("Orlen_Bay", 1)}]


def test_fever_nei_evidence_has_no_gold_sentences():
    assert gold_evidence([[[1, None, None, None]]]) == []


def test_fever_wiki_lines_parser_decodes_tokens():
    assert parse_wiki_lines("0\tParis -LRB- France -RRB- is a city .\tParis\n1\t\n") == [(0, "Paris (France) is a city.")]


def test_fever_rejects_wrong_schema(tmp_path, db):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"statement": "x"}\n')
    with pytest.raises(ValueError, match="FEVER claims schema"):
        import_fever_claims(db, bad, split="x")


def test_liar_import_preserves_six_way_labels_and_metadata(db):
    r = import_liar(db, LIAR, split="sample", is_synthetic=True)
    assert r == {"created": 6, "skipped": 0}
    rows = db.scalars(select(BenchmarkClaim).where(BenchmarkClaim.dataset_name == "liar")).all()
    assert {x.label_original for x in rows} <= set(LIAR_LABELS)
    assert "half-true" in {x.label_original for x in rows}
    r0 = next(x for x in rows if x.record_id == "s1.json")
    assert r0.evidence is None  # LIAR has no evidence passages
    assert r0.extra["speaker"] == "synthetic-speaker-a" and r0.extra["context"]
    # LIAR rows never enter the evidence corpus.
    assert db.scalar(select(Source).where(Source.dataset_name == "liar")) is None


def test_liar_rejects_wrong_column_count(tmp_path, db):
    bad = tmp_path / "bad.tsv"
    bad.write_text("1.json\ttrue\tstatement only\n")
    with pytest.raises(ValueError, match="14 columns"):
        import_liar(db, bad, split="x")


def test_liar_csv_variant_with_header(tmp_path, db):
    f = tmp_path / "liar.csv"
    header = "id,label,statement,subjects,speaker,speaker_job,state,party,a,b,c,d,e,context\n"
    f.write_text(header + 'x1.json,mostly-true,"A statement, with comma.",s,sp,j,st,p,0,0,0,0,0,ctx\n')
    assert import_liar(db, f, split="csv")["created"] == 1
