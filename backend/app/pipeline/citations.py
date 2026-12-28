"""Citation integrity checks. Run before an assessment is stored and again when it is served."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models import EvidencePassage
from app.schemas.llm import EvidenceExplanation


class CitationError(ValueError):
    pass


@dataclass(frozen=True)
class Citation:
    passage_id: str
    quote: str
    quote_start: int
    quote_end: int


def validate_citation(db: Session, c: Citation) -> EvidencePassage:
    """A citation is valid only if the passage is stored, the passage is an exact slice of its
    stored source text, and the quote is an exact slice of the passage."""
    passage = db.get(EvidencePassage, c.passage_id)
    if passage is None:
        raise CitationError(f"passage {c.passage_id} does not exist")
    src = passage.source
    if src.text[passage.char_start : passage.char_end] != passage.text:
        raise CitationError(f"passage {c.passage_id} does not match its stored source text")
    if not (0 <= c.quote_start < c.quote_end <= len(passage.text)):
        raise CitationError(f"quote offsets out of range for passage {c.passage_id}")
    if passage.text[c.quote_start : c.quote_end] != c.quote:
        raise CitationError(f"quote is not a verbatim slice of passage {c.passage_id}")
    return passage


def validate_explanation_citations(exp: EvidenceExplanation, allowed_ids: set[str]) -> None:
    """The explanation may only reference passages that were actually retrieved for this claim."""
    bad = [pid for pid in exp.cited_passage_ids if pid not in allowed_ids]
    bad += [n.passage_id for n in exp.passage_notes if n.passage_id not in allowed_ids]
    if bad:
        raise CitationError(f"explanation cites passages that were not retrieved: {sorted(set(bad))}")
