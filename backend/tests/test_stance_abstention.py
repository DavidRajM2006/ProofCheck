"""Stance assessment, abstention policy and conflicting sources."""

from __future__ import annotations

from app.config import Settings
from app.db.models import Claim
from app.ingest.corpus import SourceInput, store_source
from app.pipeline.check import check_claim
from app.pipeline.retrieval import LocalBM25Retriever
from app.pipeline.stance import PassageCandidate, assess_claim
from app.providers.llm import LocalRuleProvider


def _cand(pid: str, text: str, source: str | None = None, score: float = 1.0) -> PassageCandidate:
    return PassageCandidate(pid, source or pid, source or pid, text, score, "bm25_local", has_date=True)


def test_no_candidates_is_insufficient_none():
    j = assess_claim("The Moon is made of cheese.", [], top_k=5, corpus_sources=0)
    assert j.stance == "INSUFFICIENT" and j.is_abstention and j.coverage == "none"
    assert any("not evidence that the claim is false" in lim for lim in j.limitations)


def test_irrelevant_passages_do_not_support():
    j = assess_claim(
        "The city of Brindlemoor opened a new public library in 2019.",
        [_cand("p1", "Mars has two small moons, Phobos and Deimos.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "INSUFFICIENT" and j.coverage == "none" and j.passages == []


def test_weak_related_evidence_abstains():
    # Shares the subject but does not state the claimed fact.
    j = assess_claim(
        "The Eiffel Tower attracts seven million visitors every year.",
        [_cand("p1", "The Eiffel Tower is a wrought-iron lattice tower in Paris.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "INSUFFICIENT"
    assert j.is_abstention


def test_supports_requires_terms_and_figures():
    j = assess_claim(
        "The Eiffel Tower was completed in 1889.",
        [_cand("p1", "The Eiffel Tower in Paris was completed in 1889 for the Exposition Universelle.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "SUPPORTS" and j.coverage == "limited" and not j.is_abstention
    assert any("Only one source" in lim for lim in j.limitations)


def test_number_mismatch_refutes():
    j = assess_claim(
        "The Apollo 11 mission landed the first humans on the Moon in 1972.",
        [_cand("p1", "The Apollo 11 mission landed the first humans on the Moon on 20 July 1969.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "REFUTES"
    assert any("figure differs" in s for s in j.passages[0].signals)


def test_negation_mismatch_refutes():
    j = assess_claim(
        "The Great Wall of China is visible to the naked eye from the Moon.",
        [_cand("p1", "The Great Wall of China is not visible to the naked eye from the Moon.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "REFUTES"


def test_conflicting_sources_are_mixed_and_abstain():
    j = assess_claim(
        "Lake Verdan has a maximum depth of 112 metres.",
        [
            _cand("a", "According to the 1998 survey, Lake Verdan has a maximum depth of 112 metres.", "survey-a"),
            _cand("b", "A 2021 sonar survey reports that Lake Verdan has a maximum depth of 87 metres.", "survey-b"),
        ],
        top_k=5,
        corpus_sources=2,
    )
    assert j.stance == "MIXED"
    assert j.is_abstention
    assert {p.stance for p in j.passages} == {"supports", "refutes"}
    assert any("Sources disagree" in lim for lim in j.limitations)


def test_independent_sources_raise_coverage():
    cands = [
        _cand("a", "The Eiffel Tower was completed in 1889.", "s1"),
        _cand("b", "Construction of the Eiffel Tower was completed in 1889.", "s2"),
    ]
    j = assess_claim("The Eiffel Tower was completed in 1889.", cands, top_k=5, corpus_sources=2)
    assert j.stance == "SUPPORTS" and j.coverage == "moderate"
    # Two passages from the SAME source do not count as independent.
    same = [_cand("a", cands[0].text, "s1"), _cand("b", cands[1].text, "s1")]
    assert assess_claim("The Eiffel Tower was completed in 1889.", same, 5, 1).coverage == "limited"


def test_no_numeric_confidence_in_output():
    j = assess_claim("The Eiffel Tower was completed in 1889.", [_cand("a", "The Eiffel Tower was completed in 1889.")], 5, 1)
    assert "confidence" not in j.signals and "probability" not in j.signals


def test_end_to_end_conflict_with_stored_corpus(seeded_db):
    claim = Claim(analysis_id="x", position=0, text="Lake Verdan has a maximum depth of 112 metres.", origin="user_added")
    seeded_db.add(claim)
    seeded_db.flush()
    a = check_claim(seeded_db, claim, Settings(), LocalRuleProvider(), None)
    assert a.stance == "MIXED" and a.is_abstention
    assert len({e.passage.source_id for e in a.evidence}) == 2


def test_end_to_end_unrelated_claim_abstains(seeded_db):
    claim = Claim(analysis_id="x", position=0, text="The city of Brindlemoor opened a new public library in 2019.", origin="user_added")
    seeded_db.add(claim)
    seeded_db.flush()
    a = check_claim(seeded_db, claim, Settings(), LocalRuleProvider(), None)
    assert a.stance == "INSUFFICIENT" and a.coverage == "none" and a.evidence == []
    assert "does not mean the claim is false" in a.explanation


def test_empty_corpus_abstains(db):
    LocalBM25Retriever.invalidate()
    claim = Claim(analysis_id="x", position=0, text="Mount Everest is the highest mountain above sea level.", origin="user_added")
    db.add(claim)
    db.flush()
    a = check_claim(db, claim, Settings(), LocalRuleProvider(), None)
    assert a.stance == "INSUFFICIENT" and a.coverage == "none"


def test_reputable_but_off_topic_source_does_not_support(db):
    store_source(db, SourceInput(origin="local_corpus", title="Reputable almanac", publisher="Very Reputable",
                                 text="Mount Everest is located on the border between Nepal and China.",
                                 licence="test", provenance_note="test"))
    db.flush()
    LocalBM25Retriever.invalidate()
    claim = Claim(analysis_id="x", position=0, text="Mount Everest is 9,500 metres tall.", origin="user_added")
    db.add(claim)
    db.flush()
    a = check_claim(db, claim, Settings(), LocalRuleProvider(), None)
    assert a.stance == "INSUFFICIENT"


def test_different_attribute_is_not_a_contradiction():
    # Regression: a year in a passage about completion must not "contradict" a height claim.
    j = assess_claim(
        "The Eiffel Tower in Paris is about 330 metres tall.",
        [_cand("p1", "Construction of the Eiffel Tower in Paris was completed in 1889.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "INSUFFICIENT"
    assert all(not p.signals for p in j.passages)


def test_pronoun_sentence_uses_names_from_passage_context():
    j = assess_claim(
        "Ana Kerrow discovered the comet Kerrow-1 in 1910.",
        [_cand("p1", "Ana Kerrow is an astronomer. She discovered the comet Kerrow-1 in 1903.")],
        top_k=5,
        corpus_sources=1,
    )
    assert j.stance == "REFUTES"
    assert j.passages[0].quote == "She discovered the comet Kerrow-1 in 1903."


def test_page_title_supplies_subject_names():
    cand = PassageCandidate("p1", "s1", "s1", "Kerrow was born in Marsk in 1871.", 1.0, "bm25_local", title="Ana Kerrow")
    assert assess_claim("Ana Kerrow was born in Marsk.", [cand], 5, 1).stance == "SUPPORTS"
    # The title only provides names; it cannot supply what is said about them.
    cand2 = PassageCandidate("p2", "s2", "s2", "Kerrow lived in Marsk.", 1.0, "bm25_local", title="Ana Kerrow was born in Marsk")
    assert assess_claim("Ana Kerrow was born in Marsk.", [cand2], 5, 1).stance == "INSUFFICIENT"


def test_missing_key_predicate_term_does_not_support():
    # Regression: 4 of 5 terms match, but the one that differs is the claim's point.
    cand = PassageCandidate("p1", "s1", "s1", "Its main industry is shipbuilding.", 1.0, "bm25_local", title="Orlen Bay")
    assert assess_claim("Orlen Bay's main industry is tourism.", [cand], 5, 1).stance == "INSUFFICIENT"
