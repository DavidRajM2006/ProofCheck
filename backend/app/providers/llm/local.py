"""Deterministic, credential-free provider.

Claim extraction is heuristic: sentence splitting, filtering of non-checkable sentences
(questions, opinions, recommendations), and splitting of simple compound sentences.
Explanations are templates built only from the computed stance and stored passages."""

from __future__ import annotations

import re

from app.pipeline.text import Span, numbers, split_sentences
from app.providers.llm.base import LLMProvider, PassageForExplanation
from app.schemas.llm import ClaimExtractionResult, EvidenceExplanation, ExtractedClaim, PassageNote

_FACT_VERB = re.compile(
    r"\b(is|are|was|were|has|have|had|contains?|became|become|built|founded|located|lies|"
    r"flows?|reached|won|invented|discovered|completed|opened|launched|born|died|measures?|"
    r"covers?|holds?|produces?|causes?|caused|increased|decreased|rose|fell|reported|"
    r"announced|signed|elected|served|developed|released|began|ended|boils?|freezes?|"
    r"orbits?|takes?|stands?|spans?|consists?|remains?|reaches|makes?|made|uses?|used)\b",
    re.IGNORECASE,
)
_OPINION = re.compile(
    r"^(i|we)\s+(think|believe|feel|guess|suppose|hope)\b|^in my (opinion|view)\b|"
    r"^(personally|honestly|frankly)\b|\b(should|ought to|must)\b|^(please|let's|let us)\b",
    re.IGNORECASE,
)
_SUBJECTIVE = re.compile(
    r"\b(amazing|awesome|terrible|beautiful|ugly|wonderful|horrible|disgusting|best|worst|"
    r"greatest|delicious|boring|fantastic)\b",
    re.IGNORECASE,
)
_PRONOUN_START = re.compile(r"^(it|they|he|she|this|these)\b", re.IGNORECASE)
_SPLIT_RE = re.compile(r";\s+|,?\s+(?:and|but)\s+(?=(?:it|they|he|she|its|their|the)\b|[A-Z])")


def is_checkable(sentence: str) -> bool:
    s = sentence.strip()
    if s.endswith("?") or len(s.split()) < 4:
        return False
    if _OPINION.search(s):
        return False
    if _SUBJECTIVE.search(s) and not numbers(s):
        return False
    return bool(_FACT_VERB.search(s) or numbers(s))


def _subject_of(clause: str) -> str | None:
    m = _FACT_VERB.search(clause)
    if not m or m.start() == 0:
        return None
    subj = clause[: m.start()].strip(" ,")
    return subj if 0 < len(subj.split()) <= 8 else None


def _split_compound(span: Span) -> list[tuple[str, Span]]:
    """Split 'A is X and it was Y' into two claims; resolve a leading pronoun to A's subject."""
    parts: list[Span] = []
    pos = 0
    for m in _SPLIT_RE.finditer(span.text):
        left = span.text[pos : m.start()]
        right = span.text[m.end() :]
        if _FACT_VERB.search(left) and _FACT_VERB.search(right):
            parts.append(Span(span.start + pos, span.start + m.start(), left))
            pos = m.end()
    parts.append(Span(span.start + pos, span.end, span.text[pos:]))
    if len(parts) == 1:
        return [(span.text, span)]

    subject = _subject_of(parts[0].text)
    out: list[tuple[str, Span]] = []
    for i, p in enumerate(parts):
        claim = p.text.strip().rstrip(".;,") + "."
        if i > 0 and subject and _PRONOUN_START.match(claim):
            word = _PRONOUN_START.match(claim).group(0)  # type: ignore[union-attr]
            claim = subject + claim[len(word) :]
        elif i > 0 and claim[0].islower() and subject and not _subject_of(claim):
            claim = f"{subject} {claim}"
        out.append((claim[0].upper() + claim[1:], p))
    return out


class LocalRuleProvider(LLMProvider):
    name = "local-rules"

    def extract_claims(self, text: str, max_claims: int) -> ClaimExtractionResult:
        claims: list[ExtractedClaim] = []
        for sentence in split_sentences(text):
            if not is_checkable(sentence.text):
                continue
            for claim_text, span in _split_compound(sentence):
                if not is_checkable(claim_text):
                    continue
                try:
                    claims.append(ExtractedClaim(text=claim_text, source_span=span.text.strip()))
                except ValueError:
                    continue
                if len(claims) >= max_claims:
                    return ClaimExtractionResult(claims=claims)
        return ClaimExtractionResult(claims=claims)

    def explain(
        self,
        claim: str,
        stance: str,
        coverage: str,
        passages: list[PassageForExplanation],
    ) -> EvidenceExplanation:
        sup = [p for p in passages if p.passage_stance == "supports"]
        ref = [p for p in passages if p.passage_stance == "refutes"]
        rel = [p for p in passages if p.passage_stance == "neutral"]

        def titles(ps: list[PassageForExplanation]) -> str:
            seen: list[str] = []
            for p in ps:
                if p.source_title not in seen:
                    seen.append(p.source_title)
            return "; ".join(f"\u201c{t}\u201d" for t in seen[:3])

        if stance == "SUPPORTS":
            text = (
                f"{len(sup)} retrieved passage(s) from {titles(sup)} state the same facts as the claim "
                "(matching key terms, names and figures, with no contradicting signal)."
            )
        elif stance == "REFUTES":
            sigs = sorted({s for p in ref for s in p.signals})
            text = (
                f"{len(ref)} retrieved passage(s) from {titles(ref)} cover the same subject but "
                f"differ from the claim ({', '.join(sigs) or 'contradicting detail'})."
            )
        elif stance == "MIXED":
            text = (
                f"Retrieved sources disagree: {len(sup)} passage(s) agree with the claim and "
                f"{len(ref)} passage(s) contradict it. ProofCheck does not pick a side; "
                "review both passages and their sources."
            )
        else:
            if rel:
                text = (
                    "Related passages were found, but none states or contradicts the claim "
                    "clearly enough to draw a conclusion. This does not mean the claim is false."
                )
            else:
                text = (
                    "No sufficiently relevant evidence was found in the available sources. "
                    "This does not mean the claim is false; it is unverified here."
                )

        cited = [p.passage_id for p in (sup + ref if stance != "INSUFFICIENT" else rel)]
        notes = [
            PassageNote(passage_id=p.passage_id, why_relevant=_why(p)) for p in passages
        ]
        return EvidenceExplanation(explanation=text, cited_passage_ids=cited[:10], passage_notes=notes[:10])


def _why(p: PassageForExplanation) -> str:
    if p.passage_stance == "supports":
        return "Covers the claim's key terms and figures without a contradicting signal."
    if p.passage_stance == "refutes":
        return "Same subject as the claim, but " + (", ".join(p.signals) or "a detail differs") + "."
    return "Shares terms with the claim but does not clearly state or contradict it."
