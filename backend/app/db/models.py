"""SQLAlchemy ORM models.

Provenance rules:
- `sources.text` stores the full retrieved text; `evidence_passages` are exact slices of it
  (`sources.text[char_start:char_end] == evidence_passages.text`).
- `assessment_evidence.quote` is an exact slice of the passage text at [quote_start:quote_end].
- `claims.doc_start/doc_end` point into `submitted_documents.text` where the claim came from.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def uuid_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    title: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | checked
    extraction_provider: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    document: Mapped[SubmittedDocument] = relationship(
        back_populates="analysis", uselist=False, cascade="all, delete-orphan"
    )
    claims: Mapped[list[Claim]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", order_by="Claim.position"
    )
    evidence_documents: Mapped[list[Source]] = relationship(
        cascade="all, delete-orphan", order_by="Source.created_at"
    )


class SubmittedDocument(Base):
    __tablename__ = "submitted_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), unique=True, index=True
    )
    input_type: Mapped[str] = mapped_column(String(10))  # text | url | file
    source_url: Mapped[str | None] = mapped_column(Text)
    final_url: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    char_count: Mapped[int] = mapped_column(Integer)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    analysis: Mapped[Analysis] = relationship(back_populates="document")


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    extracted_text: Mapped[str | None] = mapped_column(Text)  # original text as extracted
    origin: Mapped[str] = mapped_column(String(20))  # extracted | user_added | user_edited
    doc_start: Mapped[int | None] = mapped_column(Integer)
    doc_end: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    analysis: Mapped[Analysis] = relationship(back_populates="claims")
    assessments: Mapped[list[ClaimAssessment]] = relationship(
        back_populates="claim", cascade="all, delete-orphan", order_by="ClaimAssessment.created_at"
    )


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    origin: Mapped[str] = mapped_column(String(30))  # local_corpus | dataset | mock_search | user_document
    # Set for documents a user added as evidence: only that analysis may use them. NULL = shared corpus.
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(300))
    domain: Mapped[str | None] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(Text)
    published_date: Mapped[str | None] = mapped_column(String(10))  # ISO date, if known
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    dataset_name: Mapped[str | None] = mapped_column(String(50))
    dataset_split: Mapped[str | None] = mapped_column(String(50))
    dataset_record_id: Mapped[str | None] = mapped_column(String(300))
    licence: Mapped[str | None] = mapped_column(String(200))
    provenance_note: Mapped[str | None] = mapped_column(Text)
    search_provider: Mapped[str | None] = mapped_column(String(50))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    passages: Mapped[list[EvidencePassage]] = relationship(
        back_populates="source", cascade="all, delete-orphan", order_by="EvidencePassage.passage_index"
    )


class EvidencePassage(Base):
    __tablename__ = "evidence_passages"
    __table_args__ = (UniqueConstraint("source_id", "passage_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    passage_index: Mapped[int] = mapped_column(Integer)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    source: Mapped[Source] = relationship(back_populates="passages")


class ClaimAssessment(Base):
    __tablename__ = "claim_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    claim_text_snapshot: Mapped[str] = mapped_column(Text)
    stance: Mapped[str] = mapped_column(String(20))  # SUPPORTS | REFUTES | MIXED | INSUFFICIENT
    is_abstention: Mapped[bool] = mapped_column(Boolean)
    coverage: Mapped[str] = mapped_column(String(20))  # none | weak | limited | moderate | strong
    explanation: Mapped[str] = mapped_column(Text)
    explanation_provider: Mapped[str] = mapped_column(String(50))
    retrieval_methods: Mapped[list] = mapped_column(JSON, default=list)
    limitations: Mapped[list] = mapped_column(JSON, default=list)
    signals: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    claim: Mapped[Claim] = relationship(back_populates="assessments")
    evidence: Mapped[list[AssessmentEvidence]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan", order_by="AssessmentEvidence.rank"
    )


class AssessmentEvidence(Base):
    """A retrieved passage cited by an assessment, with the exact quote shown to the user."""

    __tablename__ = "assessment_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    assessment_id: Mapped[str] = mapped_column(
        ForeignKey("claim_assessments.id", ondelete="CASCADE"), index=True
    )
    passage_id: Mapped[str] = mapped_column(ForeignKey("evidence_passages.id"), index=True)
    rank: Mapped[int] = mapped_column(Integer)
    retrieval_method: Mapped[str] = mapped_column(String(30))
    retrieval_score: Mapped[float] = mapped_column(Float)
    relevance: Mapped[float] = mapped_column(Float)
    passage_stance: Mapped[str] = mapped_column(String(20))  # supports | refutes | neutral
    quote: Mapped[str] = mapped_column(Text)
    quote_start: Mapped[int] = mapped_column(Integer)
    quote_end: Mapped[int] = mapped_column(Integer)
    why_relevant: Mapped[str] = mapped_column(Text)

    assessment: Mapped[ClaimAssessment] = relationship(back_populates="evidence")
    passage: Mapped[EvidencePassage] = relationship()


class UserFeedback(Base):
    __tablename__ = "user_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    assessment_id: Mapped[str | None] = mapped_column(
        ForeignKey("claim_assessments.id", ondelete="SET NULL")
    )
    rating: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    analysis_id: Mapped[str | None] = mapped_column(String(36), index=True)
    event_type: Mapped[str] = mapped_column(String(50), index=True)
    actor: Mapped[str | None] = mapped_column(String(64))  # hashed client id, never raw IP
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BenchmarkClaim(Base):
    """Benchmark records (FEVER, LIAR). Labels are kept as in the dataset and are NEVER used
    as live truth for user-submitted claims."""

    __tablename__ = "benchmark_claims"
    __table_args__ = (UniqueConstraint("dataset_name", "dataset_split", "record_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    dataset_name: Mapped[str] = mapped_column(String(50))
    dataset_split: Mapped[str] = mapped_column(String(50))
    record_id: Mapped[str] = mapped_column(String(100))
    claim: Mapped[str] = mapped_column(Text)
    label_original: Mapped[str | None] = mapped_column(String(50))
    evidence: Mapped[list | None] = mapped_column(JSON)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    licence: Mapped[str | None] = mapped_column(String(200))
    source_file: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
