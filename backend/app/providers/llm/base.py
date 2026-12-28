"""Language-model provider interface.

A provider does exactly two jobs:
1. structured claim extraction, and
2. writing a short explanation of an already-computed assessment, citing passages by ID.

It never decides stance, never retrieves evidence and never supplies quotes, URLs or dates.
All output is validated against the Pydantic schemas in `app.schemas.llm`."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.schemas.llm import ClaimExtractionResult, EvidenceExplanation


class ProviderError(RuntimeError):
    """Raised when a provider fails or returns output that does not validate."""


@dataclass(frozen=True)
class PassageForExplanation:
    passage_id: str
    quote: str
    source_title: str
    passage_stance: str  # supports | refutes | neutral
    signals: tuple[str, ...] = ()


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def extract_claims(self, text: str, max_claims: int) -> ClaimExtractionResult: ...

    @abstractmethod
    def explain(
        self,
        claim: str,
        stance: str,
        coverage: str,
        passages: list[PassageForExplanation],
    ) -> EvidenceExplanation: ...
