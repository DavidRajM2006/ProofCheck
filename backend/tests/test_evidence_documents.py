"""Documents a user adds as evidence: used alone, never shared, and always quoted verbatim."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text

from app.config import Settings
from app.db.models import AuditEvent, ClaimAssessment, EvidencePassage, Source
from app.db.session import make_engine

from .conftest import DATA, make_client

REPORT = (
    b"Harbour Foods annual report. Harbour Foods employs 420 people. The Marsk plant opened in 2016. "
    b"Harbour Foods does not sell its products outside Veloria."
)
STATEMENTS = "Harbour Foods employs 420 people. The Marsk plant opened in 2019."


def _analysis(client, body=STATEMENTS):
    r = client.post("/api/analyses", json={"text": body})
    assert r.status_code == 201, r.text
    return r.json()


def _add(client, analysis_id, data=REPORT, name="annual_report.txt"):
    return client.post(f"/api/analyses/{analysis_id}/documents", files={"file": (name, data, "text/plain")})


def _stances(client, analysis_id):
    rep = client.post(f"/api/analyses/{analysis_id}/check").json()
    return {c["text"]: c["latest_assessment"] for c in rep["claims"]}, rep


def test_statements_are_checked_against_the_document(client, SessionLocal):
    a = _analysis(client)
    client.post(f"/api/analyses/{a['id']}/claims", json={"text": "Harbour Foods sells its products outside Veloria."})
    r = _add(client, a["id"])
    assert r.status_code == 201 and r.json()["title"] == "annual_report.txt" and r.json()["passage_count"] >= 1
    got, rep = _stances(client, a["id"])
    assert got["Harbour Foods employs 420 people."]["stance"] == "SUPPORTS"
    assert got["The Marsk plant opened in 2019."]["stance"] == "REFUTES"
    assert got["Harbour Foods sells its products outside Veloria."]["stance"] == "REFUTES"
    with SessionLocal() as db:
        for asm in got.values():
            assert any("not whether it is true" in lim for lim in asm["limitations"])
            for e in asm["evidence"]:
                assert e["source"]["origin"] == "user_document"
                passage = db.get(EvidencePassage, e["passage_id"])
                assert passage.text[e["quote_start"] : e["quote_end"]] == e["quote"]
                assert passage.text in REPORT.decode()
        assert "evidence_document_added" in {x.event_type for x in db.scalars(select(AuditEvent))}
    assert any("only against the document" in lim for lim in rep["limitations"])


def test_only_the_document_is_used(client):
    # The shared demo corpus supports this claim, but the user's document does not mention it.
    a = _analysis(client, "Mars has two small moons.")
    assert _stances(client, a["id"])[0]["Mars has two small moons."]["stance"] == "SUPPORTS"
    _add(client, a["id"])
    asm = _stances(client, a["id"])[0]["Mars has two small moons."]
    assert asm["stance"] == "INSUFFICIENT" and asm["evidence"] == []


def test_document_is_invisible_to_other_analyses(client):
    before = client.get("/api/config").json()
    a, b = _analysis(client), _analysis(client)
    _add(client, a["id"])
    assert all(x["stance"] == "INSUFFICIENT" for x in _stances(client, b["id"])[0].values())
    after = client.get("/api/config").json()
    assert (before["corpus_sources"], before["corpus_passages"]) == (after["corpus_sources"], after["corpus_passages"])
    # The same file can be added elsewhere; it is stored separately.
    assert _add(client, b["id"]).status_code == 201
    doc_a = client.get(f"/api/analyses/{a['id']}").json()["evidence_documents"][0]["id"]
    assert client.delete(f"/api/analyses/{b['id']}/documents/{doc_a}").status_code == 404


def test_external_search_is_not_used_with_own_documents(SessionLocal, seeded_db):
    c = make_client(Settings(database_url="sqlite://", data_dir=DATA, search_provider="mock"), SessionLocal)
    a = _analysis(c, "The Danube flows through ten countries.")
    _add(c, a["id"])
    asm = next(iter(_stances(c, a["id"])[0].values()))
    assert asm["retrieval_methods"] == ["bm25_local"] and asm["stance"] == "INSUFFICIENT"


def test_adding_or_removing_a_document_clears_old_results(client, SessionLocal):
    a = _analysis(client)
    _stances(client, a["id"])
    doc = _add(client, a["id"]).json()
    now = client.get(f"/api/analyses/{a['id']}").json()
    assert now["status"] == "draft" and all(c["latest_assessment"] is None for c in now["claims"])
    _stances(client, a["id"])
    assert client.delete(f"/api/analyses/{a['id']}/documents/{doc['id']}").status_code == 204
    now = client.get(f"/api/analyses/{a['id']}").json()
    assert now["evidence_documents"] == [] and all(c["latest_assessment"] is None for c in now["claims"])
    with SessionLocal() as db:
        assert db.scalars(select(ClaimAssessment)).all() == []
        assert db.scalars(select(Source).where(Source.origin == "user_document")).all() == []


def test_limits_and_file_checks(client):
    a = _analysis(client)
    assert _add(client, "nope").status_code == 404
    assert _add(client, a["id"], b"%PDF-1.4", "report.pdf").status_code == 415
    assert _add(client, a["id"], b"\xff\xfe\x00bad", "report.txt").status_code == 415
    assert _add(client, a["id"], b"   ", "empty.txt").status_code == 422
    assert _add(client, a["id"], b"word " * 12_000, "long.txt").status_code == 413
    assert _add(client, a["id"], REPORT, "..\\..\\secret/annual.txt").json()["title"] == "annual.txt"
    assert _add(client, a["id"]).status_code == 409
    for i in range(4):
        assert _add(client, a["id"], REPORT + str(i).encode(), f"{i}.txt").status_code == 201
    assert _add(client, a["id"], b"One more document here.", "x.txt").status_code == 422


def test_html_document_is_reduced_to_text(client):
    a = _analysis(client, "The Marsk plant opened in 2016.")
    _add(client, a["id"], b"<h1>Report</h1><script>alert(1)</script><p>The Marsk plant opened in 2016.</p>", "r.html")
    asm = next(iter(_stances(client, a["id"])[0].values()))
    assert asm["stance"] == "SUPPORTS" and "alert" not in asm["evidence"][0]["passage_text"]


@pytest.fixture()
def alembic_config(tmp_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_path}/m.db")
    return cfg


def test_migration_up_and_down(alembic_config):
    url = alembic_config.get_main_option("sqlalchemy.url")
    command.upgrade(alembic_config, "head")
    engine = make_engine(url)
    assert "analysis_id" in {c["name"] for c in inspect(engine).get_columns("sources")}
    engine.dispose()
    command.downgrade(alembic_config, "0001")
    engine = create_engine(url)
    assert "analysis_id" not in {c["name"] for c in inspect(engine).get_columns("sources")}
    with engine.connect() as con:
        assert con.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0001"
    engine.dispose()
