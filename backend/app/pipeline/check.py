"""Orchestrates retrieval -> reranking/stance -> explanation -> citation validation -> persistence."""

from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AssessmentEvidence, Claim, ClaimAssessment, EvidencePassage, Source
from app.ingest.corpus import SourceInput, store_source
from app.pipeline.citations import Citation, CitationError, validate_citation, validate_explanation_citations
from app.pipeline.retrieval import LocalBM25Retriever, RetrievedPassage
from app.pipeline.stance import PassageCandidate, assess_claim
from app.providers.llm import LLMProvider, LocalRuleProvider, PassageForExplanation, ProviderError
from app.providers.search import SearchProvider
from app.schemas.llm import EvidenceExplanation

log = logging.getLogger(__name__)


def _search_external(db: Session, provider: SearchProvider, query: str, k: int) -> list[RetrievedPassage]:
    """Store external results verbatim, then return their passage IDs. Results are never cited
    unless they were stored first."""
    out: list[RetrievedPassage] = []
    for rank, r in enumerate(provider.search(query, limit=k)):
        src, _ = store_source(
            db,
            SourceInput(
                origin="mock_search" if provider.is_mock else "web_search",
                title=r.title,
                text=r.text,
                url=r.url,
                publisher=r.publisher,
                domain=r.domain,
                published_date=r.published_date,
                licence=r.licence,
                provenance_note=r.provenance_note,
                search_provider=provider.name,
                is_synthetic=r.is_synthetic,
            ),
        )
        for p in src.passages:
            out.append(RetrievedPassage(p.id, 1.0 / (rank + 1), f"search:{provider.name}"))
    return out


def _candidates(db: Session, hits: list[RetrievedPassage], mock_ids: set[str]) -> list[PassageCandidate]:
    by_id: dict[str, RetrievedPassage] = {}
    for h in hits:
        if h.passage_id not in by_id or h.score > by_id[h.passage_id].score:
            by_id[h.passage_id] = h
    if not by_id:
        return []
    rows = db.execute(
        select(EvidencePassage, Source).join(Source).where(EvidencePassage.id.in_(list(by_id)))
    ).all()
    cands = []
    for p, s in rows:
        h = by_id[p.id]
        cands.append(
            PassageCandidate(
                passage_id=p.id,
                source_id=s.id,
                source_key=(s.domain or "") + "|" + s.title,
                text=p.text,
                retrieval_score=h.score,
                retrieval_method=h.method,
                is_mock=s.origin == "mock_search" or p.id in mock_ids,
                has_date=bool(s.published_date),
                title=s.title,
            )
        )
    return cands


def check_claim(
    db: Session,
    claim: Claim,
    settings: Settings,
    llm: LLMProvider,
    search: SearchProvider | None,
) -> ClaimAssessment:
    # If the user added documents, they are the only evidence: the question is "does my document say this?".
    # Nothing is sent to an external search provider in that case.
    own_documents = db.scalar(select(func.count(Source.id)).where(Source.analysis_id == claim.analysis_id)) or 0
    scope = claim.analysis_id if own_documents else None
    hits = LocalBM25Retriever(db, scope).retrieve(claim.text, settings.retrieval_candidates)
    methods = ["bm25_local"]
    mock_ids: set[str] = set()
    if search is not None and not own_documents:
        ext = _search_external(db, search, claim.text, 3)
        if ext:
            methods.append(f"search:{search.name}")
            if search.is_mock:
                mock_ids = {h.passage_id for h in ext}
        hits += ext
    # BM25 and search scores are on different scales; normalise search hits to the BM25 max.
    bm_max = max((h.score for h in hits if h.method == "bm25_local"), default=1.0)
    hits = [h if h.method == "bm25_local" else RetrievedPassage(h.passage_id, h.score * bm_max, h.method) for h in hits]

    corpus_sources = own_documents or db.scalar(select(func.count(Source.id)).where(Source.analysis_id.is_(None))) or 0
    judgement = assess_claim(claim.text, _candidates(db, hits, mock_ids), settings.retrieval_top_k, corpus_sources)

    if own_documents:
        judgement.limitations.insert(
            0,
            "Checked only against the document(s) you added. The result says whether they state this, "
            "not whether it is true.",
        )

    # Explanation (LLM or local). The provider sees only stored passages and cannot alter stance.
    pfe = [
        PassageForExplanation(
            passage_id=j.candidate.passage_id,
            quote=j.quote,
            source_title=_title(db, j.candidate.source_id),
            passage_stance=j.stance,
            signals=tuple(j.signals),
        )
        for j in judgement.passages
    ]
    allowed = {p.passage_id for p in pfe}
    explanation, provider_name = _explain(llm, claim.text, judgement.stance, judgement.coverage, pfe, allowed)
    notes = {n.passage_id: n.why_relevant for n in explanation.passage_notes}
    fallback_notes = {n.passage_id: n.why_relevant for n in LocalRuleProvider().explain(
        claim.text, judgement.stance, judgement.coverage, pfe).passage_notes}

    assessment = ClaimAssessment(
        claim_id=claim.id,
        claim_text_snapshot=claim.text,
        stance=judgement.stance,
        is_abstention=judgement.is_abstention,
        coverage=judgement.coverage,
        explanation=explanation.explanation,
        explanation_provider=provider_name,
        retrieval_methods=methods,
        limitations=judgement.limitations,
        signals=judgement.signals,
    )
    for rank, j in enumerate(judgement.passages, 1):
        c = Citation(j.candidate.passage_id, j.quote, j.quote_start, j.quote_end)
        validate_citation(db, c)  # raises: a citation that fails validation is a bug, never shown
        assessment.evidence.append(
            AssessmentEvidence(
                passage_id=c.passage_id,
                rank=rank,
                retrieval_method=j.candidate.retrieval_method,
                retrieval_score=round(j.candidate.retrieval_score, 4),
                relevance=j.relevance,
                passage_stance=j.stance,
                quote=c.quote,
                quote_start=c.quote_start,
                quote_end=c.quote_end,
                why_relevant=notes.get(c.passage_id) or fallback_notes.get(c.passage_id, ""),
            )
        )
    db.add(assessment)
    db.flush()
    return assessment


def _title(db: Session, source_id: str) -> str:
    s = db.get(Source, source_id)
    return s.title if s else ""


def _explain(
    llm: LLMProvider,
    claim: str,
    stance: str,
    coverage: str,
    pfe: list[PassageForExplanation],
    allowed: set[str],
) -> tuple[EvidenceExplanation, str]:
    if not isinstance(llm, LocalRuleProvider):
        try:
            exp = llm.explain(claim, stance, coverage, pfe)
            validate_explanation_citations(exp, allowed)
            return exp, llm.name
        except (ProviderError, CitationError, ValueError) as e:
            log.warning("LLM explanation rejected (%s); using local template", e)
    local = LocalRuleProvider()
    return local.explain(claim, stance, coverage, pfe), local.name
