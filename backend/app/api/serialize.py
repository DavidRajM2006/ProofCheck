from __future__ import annotations

from collections import Counter

from app.db.models import Analysis, Claim, ClaimAssessment, Source
from app.schemas.api import (
    AnalysisOut,
    AssessmentOut,
    ClaimOut,
    DocumentOut,
    EvidenceDocumentOut,
    EvidenceOut,
    ReportOut,
    SourceOut,
)

STANCES = ("SUPPORTS", "REFUTES", "MIXED", "INSUFFICIENT")
COVERAGES = ("none", "weak", "limited", "moderate", "strong")


def assessment_out(a: ClaimAssessment) -> AssessmentOut:
    return AssessmentOut(
        id=a.id,
        claim_text_snapshot=a.claim_text_snapshot,
        stance=a.stance,  # type: ignore[arg-type]
        is_abstention=a.is_abstention,
        coverage=a.coverage,  # type: ignore[arg-type]
        explanation=a.explanation,
        explanation_provider=a.explanation_provider,
        retrieval_methods=a.retrieval_methods or [],
        limitations=a.limitations or [],
        signals=a.signals or {},
        created_at=a.created_at,
        evidence=[
            EvidenceOut(
                passage_id=e.passage_id,
                rank=e.rank,
                retrieval_method=e.retrieval_method,
                retrieval_score=e.retrieval_score,
                relevance=e.relevance,
                passage_stance=e.passage_stance,  # type: ignore[arg-type]
                quote=e.quote,
                quote_start=e.quote_start,
                quote_end=e.quote_end,
                passage_text=e.passage.text,
                why_relevant=e.why_relevant,
                source=SourceOut.model_validate(e.passage.source),
            )
            for e in a.evidence
        ],
    )


def claim_out(c: Claim) -> ClaimOut:
    latest = c.assessments[-1] if c.assessments else None
    # An assessment is stale if the claim text changed after it was made.
    if latest is not None and latest.claim_text_snapshot != c.text:
        latest = None
    return ClaimOut(
        id=c.id,
        position=c.position,
        text=c.text,
        extracted_text=c.extracted_text,
        origin=c.origin,
        doc_start=c.doc_start,
        doc_end=c.doc_end,
        latest_assessment=assessment_out(latest) if latest else None,
    )


def evidence_document_out(s: Source) -> EvidenceDocumentOut:
    return EvidenceDocumentOut(id=s.id, title=s.title, char_count=len(s.text), passage_count=len(s.passages))


def analysis_out(a: Analysis, notices: list[str] | None = None) -> AnalysisOut:
    return AnalysisOut(
        id=a.id,
        title=a.title,
        status=a.status,
        extraction_provider=a.extraction_provider,
        created_at=a.created_at,
        document=DocumentOut.model_validate(a.document),
        claims=[claim_out(c) for c in a.claims],
        evidence_documents=[evidence_document_out(s) for s in a.evidence_documents],
        notices=notices or [],
    )


def report_out(a: Analysis) -> ReportOut:
    claims = [claim_out(c) for c in a.claims]
    assessed = [c.latest_assessment for c in claims if c.latest_assessment]
    stance_counts = {s: 0 for s in STANCES} | Counter(x.stance for x in assessed)
    coverage_counts = {c: 0 for c in COVERAGES} | Counter(x.coverage for x in assessed)
    sources = {e.source.id for x in assessed for e in x.evidence}
    abst = sum(1 for x in assessed if x.is_abstention)
    n = len(claims)
    parts = [f"{len(assessed)} of {n} claim(s) were checked against retrieved evidence."]
    if assessed:
        parts.append(
            f"{stance_counts['SUPPORTS']} supported, {stance_counts['REFUTES']} contradicted, "
            f"{stance_counts['MIXED']} with conflicting evidence and {stance_counts['INSUFFICIENT']} "
            "with insufficient evidence."
        )
        parts.append(
            "This is a claim-by-claim evidence assessment, not a verdict on the whole text: "
            "a text can contain accurate, inaccurate and unverifiable claims at the same time."
        )
    limitations = [
        "Claims were extracted automatically and may be incomplete; review and edit them.",
        (
            "Claims were checked only against the document(s) you added. A result says whether they state "
            "the claim, not whether it is true."
            if a.evidence_documents
            else "Evidence is limited to the indexed local corpus and any configured search provider."
        ),
        "Insufficient or conflicting evidence means 'unverified here', not 'false'.",
        "No numeric confidence is shown because the system is not calibrated.",
    ]
    if any(e.source.is_synthetic for x in assessed for e in x.evidence):
        limitations.append("Some cited sources are synthetic demo documents, not real publications.")
    if any(e.source.origin == "mock_search" for x in assessed for e in x.evidence):
        limitations.append("Some cited sources are MOCK search fixtures, not live web results.")
    return ReportOut(
        analysis_id=a.id,
        status=a.status,
        claim_count=n,
        assessed_count=len(assessed),
        stance_counts=dict(stance_counts),
        coverage_counts=dict(coverage_counts),
        abstention_count=abst,
        sources_cited=len(sources),
        summary=" ".join(parts),
        limitations=limitations,
        claims=claims,
    )
