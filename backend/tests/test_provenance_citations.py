"""Evidence provenance and citation integrity."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import Settings
from app.db.models import Claim, EvidencePassage, Source
from app.ingest.corpus import SourceInput, store_source
from app.pipeline.check import _explain, check_claim
from app.pipeline.citations import Citation, CitationError, validate_citation, validate_explanation_citations
from app.providers.llm import LLMProvider, LocalRuleProvider, PassageForExplanation, ProviderError
from app.schemas.llm import EvidenceExplanation


def test_corpus_sources_carry_provenance(seeded_db):
    sources = seeded_db.scalars(select(Source)).all()
    assert len(sources) == 13
    for s in sources:
        assert s.licence and s.provenance_note and s.dataset_name == "proofcheck-demo-corpus"
        assert s.is_synthetic is True
        assert s.passages
        for p in s.passages:
            assert s.text[p.char_start : p.char_end] == p.text


def test_store_source_is_idempotent(db):
    inp = SourceInput(origin="local_corpus", title="T", text="Alpha is beta. Gamma is delta.", licence="l", provenance_note="n")
    s1, c1 = store_source(db, inp)
    s2, c2 = store_source(db, inp)
    assert c1 and not c2 and s1.id == s2.id


def test_validate_citation_accepts_exact_slice(seeded_db):
    p = seeded_db.scalars(select(EvidencePassage)).first()
    validate_citation(seeded_db, Citation(p.id, p.text[0:10], 0, 10))


def test_validate_citation_rejects_fabricated_passage(seeded_db):
    with pytest.raises(CitationError, match="does not exist"):
        validate_citation(seeded_db, Citation("not-a-real-id", "anything", 0, 8))


def test_validate_citation_rejects_altered_quote(seeded_db):
    p = seeded_db.scalars(select(EvidencePassage)).first()
    with pytest.raises(CitationError, match="verbatim"):
        validate_citation(seeded_db, Citation(p.id, "Totally invented quote", 0, 22))


def test_validate_citation_rejects_tampered_passage(seeded_db):
    p = seeded_db.scalars(select(EvidencePassage)).first()
    p.text = "Tampered " + p.text
    seeded_db.flush()
    with pytest.raises(CitationError, match="stored source text"):
        validate_citation(seeded_db, Citation(p.id, p.text[:5], 0, 5))


def test_explanation_cannot_cite_unretrieved_passages():
    exp = EvidenceExplanation(explanation="Supported.", cited_passage_ids=["p1", "p-invented"])
    with pytest.raises(CitationError):
        validate_explanation_citations(exp, {"p1"})


class _RogueLLM(LLMProvider):
    name = "rogue"

    def extract_claims(self, text, max_claims):
        raise ProviderError("unused")

    def explain(self, claim, stance, coverage, passages):
        return EvidenceExplanation(explanation="A secret report confirms it.", cited_passage_ids=["fabricated-id"])


def test_rogue_llm_explanation_is_replaced_by_local_template():
    pfe = [PassageForExplanation("p1", "Mars has two small moons.", "Moons of Mars", "supports")]
    exp, provider = _explain(_RogueLLM(), "Mars has two moons.", "SUPPORTS", "limited", pfe, {"p1"})
    assert provider == "local-rules"
    assert exp.cited_passage_ids == ["p1"]


def test_assessment_evidence_is_verbatim_and_from_store(seeded_db):
    claim = Claim(analysis_id="x", position=0, text="The Eiffel Tower was completed in 1889.", origin="user_added")
    seeded_db.add(claim)
    seeded_db.flush()
    a = check_claim(seeded_db, claim, Settings(), LocalRuleProvider(), None)
    assert a.stance == "SUPPORTS"
    assert len(a.evidence) >= 2
    for e in a.evidence:
        p = seeded_db.get(EvidencePassage, e.passage_id)
        assert p is not None
        assert p.text[e.quote_start : e.quote_end] == e.quote
        assert p.source.text[p.char_start : p.char_end] == p.text
