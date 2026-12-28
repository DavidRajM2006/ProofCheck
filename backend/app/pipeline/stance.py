"""Reranking, per-passage stance and claim-level aggregation with an explicit abstention policy.

Fixed rules find the signals (`signals.py`) and decide what can never count as support. A small learned
model (`features.py`) weighs them. A contradiction always needs a named signal, which is recorded and shown.
No numeric "confidence" is produced; the output is a stance plus a qualitative coverage level.

Abstention policy
-----------------
- No passage passes the relevance gate                    -> INSUFFICIENT, coverage "none"
- Relevant passages exist but none is conclusive          -> INSUFFICIENT, coverage "weak"
- Conclusive passages both support and contradict          -> MIXED (an abstention: no verdict)
- Only supporting / only contradicting conclusive passages -> SUPPORTS / REFUTES
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.pipeline import features
from app.pipeline.features import ENTITY_MIN, RELEVANCE_MIN
from app.pipeline.text import Span, content_tokens, split_sentences

WORDS_MIN = 0.4  # below this, a sentence can neither support nor contradict

_CAP_RE = re.compile(r"\b[A-Z][a-zA-Z]+\b")


@dataclass
class PassageCandidate:
    passage_id: str
    source_id: str
    source_key: str  # used to count independent sources (domain or title)
    text: str
    retrieval_score: float
    retrieval_method: str
    is_mock: bool = False
    has_date: bool = False
    # Source title. Used only as context for names, because encyclopedic sentences often rely on
    # the page title for their subject ("Kerrow was born in Marsk" on the "Ana Kerrow" page).
    title: str = ""


@dataclass
class PassageJudgement:
    candidate: PassageCandidate
    quote: str
    quote_start: int
    quote_end: int
    relevance: float
    stance: str  # supports | refutes | neutral
    relevant: bool
    signals: list[str] = field(default_factory=list)


@dataclass
class ClaimJudgement:
    stance: str
    is_abstention: bool
    coverage: str
    passages: list[PassageJudgement]
    limitations: list[str]
    signals: dict


def _entities(text: str) -> set[str]:
    """Capitalised words, excluding a sentence-initial stopword, as stemmed lowercase tokens."""
    words = _CAP_RE.findall(text)
    ents = set()
    for w in words:
        toks = content_tokens(w)
        if toks:
            ents.add(toks[0])
    return ents


def _coverage(claim_toks: set[str], passage_toks: set[str]) -> float:
    return len(claim_toks & passage_toks) / len(claim_toks) if claim_toks else 0.0


def compare_passage(claim: str, cand: PassageCandidate, bm25_norm: float) -> tuple[Span, features.Comparison]:
    """Pick the sentence of the passage that fits the claim best and compare the two."""
    claim_all = set(content_tokens(claim))
    claim_words = {t for t in claim_all if not t[0].isdigit()}
    claim_ents = _entities(claim)
    passage_toks = set(content_tokens(cand.text)) | (set(content_tokens(cand.title)) & claim_ents)
    # Names may come from anywhere in the passage (so "She discovered..." can match
    # "Ana Kerrow discovered..."), but what is predicated must be in the quoted sentence.
    ent_ctx = claim_ents & passage_toks

    best, best_score = Span(0, len(cand.text), cand.text), -1.0
    for s in split_sentences(cand.text):
        toks = set(content_tokens(s.text)) | ent_ctx
        score = _coverage(claim_words, toks) + 0.25 * _coverage(claim_all, toks)
        if score > best_score:
            best, best_score = s, score
    return best, features.compare(claim, best.text, cand.title, passage_toks, claim_ents, bm25_norm)


def judge_passage(claim: str, cand: PassageCandidate, bm25_norm: float) -> PassageJudgement:
    quote, comparison = compare_passage(claim, cand, bm25_norm)
    values = comparison.values
    claim_ents = _entities(claim)
    ent_cov = _coverage(claim_ents, set(content_tokens(cand.text + " " + cand.title))) if claim_ents else 1.0

    stance = "neutral"
    signals: list[str] = []
    if values["words_found"] >= WORDS_MIN:
        verdict = features.verdict(comparison)
        if verdict == "contradicts":
            stance, signals = "refutes", comparison.reasons
        elif verdict == "supports":
            stance = "supports"

    return PassageJudgement(
        candidate=cand,
        quote=quote.text,
        quote_start=quote.start,
        quote_end=quote.end,
        relevance=round(0.7 * values["words_found"] + 0.3 * bm25_norm, 4),
        stance=stance,
        relevant=stance != "neutral" or (values["words_found"] >= RELEVANCE_MIN and ent_cov >= ENTITY_MIN),
        signals=signals,
    )


def assess_claim(claim: str, candidates: list[PassageCandidate], top_k: int, corpus_sources: int) -> ClaimJudgement:
    max_score = max((c.retrieval_score for c in candidates), default=0.0) or 1.0
    judged = [judge_passage(claim, c, c.retrieval_score / max_score) for c in candidates]
    # Rerank: conclusive passages first, then by relevance.
    judged.sort(key=lambda j: (not j.relevant, j.stance == "neutral", -j.relevance))
    shown = [j for j in judged if j.relevant][:top_k]

    sup = [j for j in shown if j.stance == "supports"]
    ref = [j for j in shown if j.stance == "refutes"]
    sup_sources = {j.candidate.source_key for j in sup}
    ref_sources = {j.candidate.source_key for j in ref}

    if not shown:
        stance, coverage = "INSUFFICIENT", "none"
    elif sup and ref:
        stance = "MIXED"
        coverage = "moderate" if len(sup_sources | ref_sources) >= 2 else "limited"
    elif sup or ref:
        stance = "SUPPORTS" if sup else "REFUTES"
        n = len(sup_sources or ref_sources)
        coverage = "strong" if n >= 3 else "moderate" if n == 2 else "limited"
    else:
        stance, coverage = "INSUFFICIENT", "weak"

    limitations = [
        "Assessment is limited to the sources available to ProofCheck "
        f"({corpus_sources} indexed source(s)); evidence that exists elsewhere is not considered.",
        "Matching is lexical: paraphrases can be missed, and context, implication or satire are not understood.",
    ]
    conclusive = sup + ref
    if stance in ("SUPPORTS", "REFUTES") and coverage == "limited":
        limitations.append("Only one source addresses this claim directly.")
    if any(j.candidate.is_mock for j in shown):
        limitations.append("Some evidence comes from MOCK search fixtures, not a live web search.")
    if shown and not all(j.candidate.has_date for j in shown):
        limitations.append("Publication date is unknown for some sources; evidence may be outdated.")
    if stance == "REFUTES":
        limitations.append(
            "Automatic contradiction detection is error-prone (on the FEVER dev benchmark about one in three "
            "'contradicted' results was wrong); read the passage before relying on it."
        )
    if stance == "MIXED":
        limitations.append("Sources disagree; ProofCheck does not decide which source is right.")
    if stance == "INSUFFICIENT":
        limitations.append("Insufficient evidence is not evidence that the claim is false.")
    limitations.append("Source credibility is not scored; a reputable source may still not address the claim.")

    return ClaimJudgement(
        stance=stance,
        is_abstention=stance in ("MIXED", "INSUFFICIENT"),
        coverage=coverage,
        passages=shown,
        limitations=limitations,
        signals={
            "candidates_considered": len(candidates),
            "relevant_passages": len(shown),
            "supporting_passages": len(sup),
            "contradicting_passages": len(ref),
            "supporting_sources": len(sup_sources),
            "contradicting_sources": len(ref_sources),
            "conclusive_passages": len(conclusive),
            "thresholds": {
                "relevance_min": RELEVANCE_MIN,
                "entity_min": ENTITY_MIN,
                "said_min": features.SAID_MIN,
                "support_min": features.SUPPORT_MIN,
                "words_min": WORDS_MIN,
                "support_cutoff": features.cutoff("supports"),
                "contradict_cutoff": features.cutoff("contradicts"),
            },
        },
    )
