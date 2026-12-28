from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Stance = Literal["SUPPORTS", "REFUTES", "MIXED", "INSUFFICIENT"]
Coverage = Literal["none", "weak", "limited", "moderate", "strong"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CreateAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    url: str | None = None
    title: str | None = Field(default=None, max_length=300)


class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class ClaimUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class SourceOut(ORM):
    id: str
    origin: str
    title: str
    publisher: str | None
    domain: str | None
    url: str | None
    published_date: str | None
    retrieved_at: datetime
    dataset_name: str | None
    dataset_split: str | None
    licence: str | None
    provenance_note: str | None
    search_provider: str | None
    is_synthetic: bool


class EvidenceOut(BaseModel):
    passage_id: str
    rank: int
    retrieval_method: str
    retrieval_score: float
    relevance: float
    passage_stance: Literal["supports", "refutes", "neutral"]
    quote: str
    quote_start: int
    quote_end: int
    passage_text: str
    why_relevant: str
    source: SourceOut


class AssessmentOut(BaseModel):
    id: str
    claim_text_snapshot: str
    stance: Stance
    is_abstention: bool
    coverage: Coverage
    explanation: str
    explanation_provider: str
    retrieval_methods: list[str]
    limitations: list[str]
    signals: dict
    created_at: datetime
    evidence: list[EvidenceOut]


class ClaimOut(BaseModel):
    id: str
    position: int
    text: str
    extracted_text: str | None
    origin: str
    doc_start: int | None
    doc_end: int | None
    latest_assessment: AssessmentOut | None = None


class EvidenceDocumentOut(BaseModel):
    """A document the user added as evidence for one analysis."""

    id: str
    title: str
    char_count: int
    passage_count: int


class DocumentOut(ORM):
    input_type: str
    source_url: str | None
    final_url: str | None
    filename: str | None
    text: str
    char_count: int


class AnalysisOut(BaseModel):
    id: str
    title: str | None
    status: str
    extraction_provider: str
    created_at: datetime
    document: DocumentOut
    claims: list[ClaimOut]
    evidence_documents: list[EvidenceDocumentOut] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)


class ReportOut(BaseModel):
    analysis_id: str
    status: str
    claim_count: int
    assessed_count: int
    stance_counts: dict[str, int]
    coverage_counts: dict[str, int]
    abstention_count: int
    sources_cited: int
    summary: str
    limitations: list[str]
    claims: list[ClaimOut]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: str
    claim_id: str | None = None
    assessment_id: str | None = None
    rating: Literal["helpful", "not_helpful", "wrong_stance", "bad_evidence", "missed_claim", "other"]
    comment: str | None = None


class ConfigOut(BaseModel):
    llm_provider: str
    llm_active: bool
    search_provider: str
    search_is_mock: bool
    url_fetch_enabled: bool
    max_text_chars: int
    max_upload_bytes: int
    max_claims: int
    max_claim_chars: int
    max_evidence_documents: int
    corpus_sources: int
    corpus_passages: int
