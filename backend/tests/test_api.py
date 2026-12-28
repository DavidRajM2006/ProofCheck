"""End-to-end API flow, limits, rate limiting and audit trail."""

from __future__ import annotations

from sqlalchemy import select

from app.config import Settings
from app.db.models import AuditEvent, EvidencePassage

from .conftest import DATA, make_client

DEMO = (DATA / "demo" / "demo_article.txt").read_text(encoding="utf-8")


def _create(client, text=DEMO):
    r = client.post("/api/analyses", json={"text": text})
    assert r.status_code == 201, r.text
    return r.json()


def test_health_and_config(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    cfg = client.get("/api/config").json()
    assert cfg["llm_provider"] == "local-rules" and cfg["llm_active"] is False
    assert cfg["search_provider"] == "none" and cfg["url_fetch_enabled"] is False
    assert cfg["corpus_sources"] == 13


def test_full_demo_flow(client, SessionLocal):
    a = _create(client)
    texts = [c["text"] for c in a["claims"]]
    assert not any("beautiful" in t for t in texts)
    assert not any(t.endswith("?") for t in texts)
    doc = a["document"]["text"]
    for c in a["claims"]:
        assert doc[c["doc_start"] : c["doc_end"]]

    # Edit, delete and add claims before checking.
    mars = next(c for c in a["claims"] if c["text"].startswith("Mars"))
    r = client.patch(f"/api/claims/{mars['id']}", json={"text": "Mars has two small moons, Phobos and Deimos."})
    assert r.status_code == 200 and r.json()["origin"] == "user_edited"
    everest = next(c for c in a["claims"] if "Everest" in c["text"])
    assert client.delete(f"/api/claims/{everest['id']}").status_code == 204
    r = client.post(f"/api/analyses/{a['id']}/claims", json={"text": "Light travels through a vacuum at about 299,792 kilometres per second."})
    assert r.status_code == 201 and r.json()["origin"] == "user_added"

    report = client.post(f"/api/analyses/{a['id']}/check").json()
    by_text = {c["text"]: c["latest_assessment"] for c in report["claims"]}
    stance = {t: x["stance"] for t, x in by_text.items()}
    assert stance["The Eiffel Tower in Paris was completed in 1889."] == "SUPPORTS"
    assert stance["The Eiffel Tower in Paris is about 330 metres tall."] == "SUPPORTS"
    assert stance["The Great Wall of China is visible to the naked eye from the Moon."] == "REFUTES"
    assert stance["Lake Verdan has a maximum depth of 112 metres."] == "MIXED"
    assert stance["The Apollo 11 mission landed the first humans on the Moon in 1972."] == "REFUTES"
    assert stance["The city of Brindlemoor opened a new public library in 2019."] == "INSUFFICIENT"
    assert stance["Light travels through a vacuum at about 299,792 kilometres per second."] == "SUPPORTS"

    # No whole-article verdict and no probability.
    assert "verdict" not in report and "confidence" not in str(report).lower().replace("no numeric confidence", "")
    assert sum(report["stance_counts"].values()) == report["assessed_count"]
    assert "not a verdict on the whole text" in report["summary"]

    # Every displayed quote is a verbatim slice of a stored passage, with source metadata.
    with SessionLocal() as db:
        for x in by_text.values():
            for e in x["evidence"]:
                p = db.get(EvidencePassage, e["passage_id"])
                assert p.text[e["quote_start"] : e["quote_end"]] == e["quote"]
                assert e["source"]["title"] and e["source"]["licence"]
        events = {e.event_type for e in db.scalars(select(AuditEvent)).all()}
    assert {"analysis_created", "claim_edited", "claim_deleted", "claim_added", "check_run"} <= events

    # Feedback.
    asm = by_text["Lake Verdan has a maximum depth of 112 metres."]
    claim_id = next(c["id"] for c in report["claims"] if c["text"].startswith("Lake Verdan"))
    r = client.post("/api/feedback", json={"analysis_id": a["id"], "claim_id": claim_id, "assessment_id": asm["id"], "rating": "helpful"})
    assert r.status_code == 201

    # Source text is inspectable.
    src = asm["evidence"][0]["source"]["id"]
    assert client.get(f"/api/sources/{src}/text").json()["text"]


def test_editing_claim_invalidates_old_assessment(client):
    a = _create(client, "Mars has two small moons.")
    client.post(f"/api/analyses/{a['id']}/check")
    cid = a["claims"][0]["id"]
    client.patch(f"/api/claims/{cid}", json={"text": "Mars has three small moons."})
    rep = client.get(f"/api/analyses/{a['id']}/report").json()
    assert rep["claims"][0]["latest_assessment"] is None


def test_input_limits(settings, SessionLocal, seeded_db):
    settings.max_text_chars = 100
    c = make_client(settings, SessionLocal)
    assert c.post("/api/analyses", json={"text": "x" * 101}).status_code == 413
    assert c.post("/api/analyses", json={}).status_code == 422
    assert c.post("/api/analyses", json={"text": "a", "url": "https://example.com"}).status_code == 422
    a = c.post("/api/analyses", json={"text": "Mars has two small moons."}).json()
    assert c.post(f"/api/analyses/{a['id']}/claims", json={"text": "short"}).status_code == 422
    assert c.post(f"/api/analyses/{a['id']}/claims", json={"text": "word " * 200}).status_code == 422


def test_url_ingestion_disabled_by_default(client):
    r = client.post("/api/analyses", json={"url": "https://example.com"})
    assert r.status_code == 403


def test_url_ingestion_blocks_private_targets(settings, SessionLocal, seeded_db):
    settings.url_fetch_enabled = True
    c = make_client(settings, SessionLocal)
    r = c.post("/api/analyses", json={"url": "http://127.0.0.1:8000/api/health"})
    assert r.status_code == 400 and "not allowed" in r.json()["detail"]


def test_upload(client):
    r = client.post("/api/analyses/upload", files={"file": ("a.html", b"<p>Mars has two small moons.</p><script>x</script>", "text/html")})
    assert r.status_code == 201 and r.json()["claims"][0]["text"] == "Mars has two small moons."
    r = client.post("/api/analyses/upload", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 415


def test_rate_limit(settings, SessionLocal, seeded_db):
    settings.rate_limit_heavy_per_minute = 2
    c = make_client(settings, SessionLocal)
    codes = [c.post("/api/analyses", json={"text": "Mars has two small moons."}).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_mock_search_is_labelled(SessionLocal, seeded_db):
    s = Settings(database_url="sqlite://", data_dir=DATA, search_provider="mock")
    c = make_client(s, SessionLocal)
    assert c.get("/api/config").json()["search_is_mock"] is True
    a = c.post("/api/analyses", json={"text": "The Danube flows through ten countries."}).json()
    rep = c.post(f"/api/analyses/{a['id']}/check").json()
    asm = rep["claims"][0]["latest_assessment"]
    assert asm["stance"] == "SUPPORTS"
    assert asm["evidence"][0]["source"]["origin"] == "mock_search"
    assert any("MOCK" in lim for lim in asm["limitations"])
    assert any("MOCK" in lim for lim in rep["limitations"])


def test_feedback_validation(client):
    a = _create(client, "Mars has two small moons.")
    assert client.post("/api/feedback", json={"analysis_id": a["id"], "rating": "amazing"}).status_code == 422
    assert client.post("/api/feedback", json={"analysis_id": "nope", "rating": "helpful"}).status_code == 404
