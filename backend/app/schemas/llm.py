"""Schemas every language-model (or local fallback) response must validate against.

The model may only produce claim text and explanation prose. It can reference evidence only
by passage ID; quotes, URLs, titles and dates are always taken from the database."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CLAIM_CHARS = 500


class ExtractedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(description="One atomic, checkable factual claim, rewritten to stand alone.")
    source_span: str = Field(
        description="The exact, verbatim substring of the input text that this claim comes from."
    )

    @field_validator("text", "source_span")
    @classmethod
    def _strip_nonempty(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("must not be empty")
        if len(v) > MAX_CLAIM_CHARS * 2:
            raise ValueError("too long")
        return v

    @field_validator("text")
    @classmethod
    def _claim_len(cls, v: str) -> str:
        if len(v) > MAX_CLAIM_CHARS:
            raise ValueError(f"claim longer than {MAX_CLAIM_CHARS} characters")
        if len(v.split()) < 3:
            raise ValueError("claim too short to be checkable")
        return v


class ClaimExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[ExtractedClaim] = Field(max_length=100)


class PassageNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passage_id: str
    why_relevant: str = Field(max_length=600)


class EvidenceExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(max_length=1500)
    cited_passage_ids: list[str] = Field(max_length=10)
    passage_notes: list[PassageNote] = Field(default_factory=list, max_length=10)

    @field_validator("explanation")
    @classmethod
    def _no_links(cls, v: str) -> str:
        # Sources and links are rendered from stored metadata only; prose must not carry them.
        low = v.lower()
        if "http://" in low or "https://" in low or "www." in low:
            raise ValueError("explanation must not contain URLs")
        if not v.strip():
            raise ValueError("must not be empty")
        return v.strip()
