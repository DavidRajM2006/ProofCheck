"""Claim extraction: schema validation, provider fallback and source offsets."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.pipeline.extract import extract_claims, locate_span
from app.providers.llm import LLMProvider, LocalRuleProvider, ProviderError
from app.schemas.llm import ClaimExtractionResult, EvidenceExplanation, ExtractedClaim


def test_extracted_claim_rejects_empty_and_short():
    with pytest.raises(ValidationError):
        ExtractedClaim(text="   ", source_span="x")
    with pytest.raises(ValidationError):
        ExtractedClaim(text="Paris", source_span="Paris")


def test_extracted_claim_rejects_overlong_and_extra_fields():
    with pytest.raises(ValidationError):
        ExtractedClaim(text="word " * 200, source_span="word")
    with pytest.raises(ValidationError):
        ClaimExtractionResult.model_validate({"claims": [{"text": "The sky is blue today.", "source_span": "x", "confidence": 0.9}]})


def test_explanation_rejects_urls():
    with pytest.raises(ValidationError):
        EvidenceExplanation(explanation="See https://example.com for proof.", cited_passage_ids=[])


def test_explanation_requires_valid_json_shape():
    with pytest.raises(ValidationError):
        EvidenceExplanation.model_validate({"explanation": "ok", "cited_passage_ids": "p1"})


def test_local_extraction_offsets_point_into_document():
    doc = "The Eiffel Tower in Paris was completed in 1889. I think it is lovely. Is it tall?"
    claims, provider, _ = extract_claims(doc, LocalRuleProvider(), 10)
    assert provider == "local-rules"
    assert [c.text for c in claims] == ["The Eiffel Tower in Paris was completed in 1889."]
    c = claims[0]
    assert doc[c.doc_start : c.doc_end] == c.source_span


def test_local_extraction_splits_compound_and_resolves_pronoun():
    doc = "The Eiffel Tower in Paris was completed in 1889, and it is about 330 metres tall."
    claims, _, _ = extract_claims(doc, LocalRuleProvider(), 10)
    texts = [c.text for c in claims]
    assert texts[0].startswith("The Eiffel Tower in Paris was completed in 1889")
    assert texts[1] == "The Eiffel Tower in Paris is about 330 metres tall."
    for c in claims:
        assert doc[c.doc_start : c.doc_end] == c.source_span


def test_skips_opinions_questions_and_recommendations():
    doc = "Many visitors say it is the most beautiful monument. Should we go? We should visit more museums."
    claims, _, _ = extract_claims(doc, LocalRuleProvider(), 10)
    assert claims == []


class _BrokenProvider(LLMProvider):
    name = "broken"

    def extract_claims(self, text, max_claims):
        raise ProviderError("invalid JSON from model")

    def explain(self, *a, **k):
        raise ProviderError("nope")


class _HallucinatingProvider(LLMProvider):
    """Returns a claim whose source span does not exist in the document."""

    name = "hallucinating"

    def extract_claims(self, text, max_claims):
        return ClaimExtractionResult(claims=[ExtractedClaim(text="Mars has three moons.", source_span="Mars has three moons")])

    def explain(self, *a, **k):
        raise ProviderError("nope")


def test_provider_failure_falls_back_to_local_rules():
    claims, provider, notices = extract_claims("Mount Everest is the highest mountain above sea level.", _BrokenProvider(), 5)
    assert provider == "local-rules"
    assert len(claims) == 1
    assert any("local rules" in n for n in notices)


def test_unlocatable_span_has_no_offsets_and_is_flagged():
    claims, _, notices = extract_claims("Mars has two small moons.", _HallucinatingProvider(), 5)
    assert claims[0].doc_start is None and claims[0].doc_end is None
    assert any("could not be matched" in n for n in notices)


def test_locate_span_whitespace_tolerant():
    doc = "Alpha beta.\nThe   Tessel is 412\nkilometres long."
    start, end = locate_span(doc, "The Tessel is 412 kilometres long.")
    assert doc[start:end].split() == "The Tessel is 412 kilometres long.".split()


def test_max_claims_limit_enforced():
    doc = " ".join(f"Town number {i} was founded in {1700 + i}." for i in range(30))
    claims, _, notices = extract_claims(doc, LocalRuleProvider(), 5)
    assert len(claims) == 5
    assert any("limit" in n for n in notices)
