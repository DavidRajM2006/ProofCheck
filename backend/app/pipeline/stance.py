"""Reranking, per-passage stance and claim-level aggregation with an explicit abstention policy.

Everything here is rule-based and inspectable: every decision records the signals behind it.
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

from app.pipeline.text import content_tokens, has_negation, numbers, split_sentences

# Thresholds are deliberately conservative; see docs/architecture.md.
RELEVANCE_MIN = 0.45  # fraction of claim terms (excluding numbers) found in the passage sentence
SUPPORT_MIN = 0.8  # fraction of all claim terms required for a "supports" passage
ENTITY_MIN = 0.5  # fraction of claim names that must appear for the passage to be on-topic
PREDICATE_MIN = 0.5  # fraction of non-name claim terms the quoted sentence must share to contradict

ANTONYMS: list[tuple[str, str]] = [
    ("largest", "smallest"), ("highest", "lowest"), ("tallest", "shortest"), ("longest", "shortest"),
    ("increase", "decrease"), ("rose", "fell"), ("before", "after"), ("first", "last"),
    ("north", "south"), ("east", "west"), ("northern", "southern"), ("eastern", "western"), ("above", "below"), ("more", "less"), ("won", "lost"),
    ("alive", "dead"), ("open", "closed"), ("true", "false"), ("legal", "illegal"),
    ("oldest", "youngest"), ("deepest", "shallowest"), ("hottest", "coldest"), ("major", "minor"),
    ("maximum", "minimum"), ("inside", "outside"), ("start", "end"),
]
_ANT = {}
for a, b in ANTONYMS:
    _ANT.setdefault(a, set()).add(b)
    _ANT.setdefault(b, set()).add(a)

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


def judge_passage(claim: str, cand: PassageCandidate, bm25_norm: float) -> PassageJudgement:
    claim_all = set(content_tokens(claim))
    claim_nums = numbers(claim)
    claim_words = {t for t in claim_all if not t[0].isdigit()}
    claim_ents = _entities(claim)

    claim_pred = claim_words - claim_ents  # what is said about the named subject
    passage_toks = set(content_tokens(cand.text)) | (set(content_tokens(cand.title)) & claim_ents)
    # Names may come from anywhere in the passage (so "She discovered..." can match
    # "Ana Kerrow discovered..."), but what is predicated must be in the quoted sentence.
    ent_ctx = claim_ents & passage_toks

    # Pick the single best sentence of the passage as the displayed, verbatim quote.
    best = None
    for s in split_sentences(cand.text) or []:
        toks = set(content_tokens(s.text)) | ent_ctx
        score = _coverage(claim_words, toks) + 0.25 * _coverage(claim_all, toks)
        if best is None or score > best[0]:
            best = (score, s)
    if best is None:
        q_start, q_end, quote = 0, len(cand.text), cand.text
    else:
        q_start, q_end, quote = best[1].start, best[1].end, best[1].text

    sent_toks = set(content_tokens(quote))
    q_toks = sent_toks | ent_ctx
    word_cov = _coverage(claim_words, q_toks)
    all_cov = _coverage(claim_all, q_toks)
    pred_cov = _coverage(claim_pred, sent_toks) if claim_pred else 1.0
    ent_cov = _coverage(claim_ents, passage_toks) if claim_ents else 1.0
    relevance = round(0.7 * word_cov + 0.3 * bm25_norm, 4)

    signals: list[str] = []
    relevant = word_cov >= RELEVANCE_MIN and ent_cov >= ENTITY_MIN
    # A contradiction only counts if the sentence talks about the same predicate; otherwise a
    # passage about a different attribute (e.g. a year vs a height) would look contradictory.
    same_predicate = pred_cov >= PREDICATE_MIN
    stance = "neutral"
    if relevant and same_predicate:
        if has_negation(claim) != has_negation(quote):
            signals.append("negation differs between claim and passage")
        q_nums = numbers(quote)
        missing = claim_nums - q_nums
        if claim_nums and q_nums and missing:
            signals.append(
                f"figure differs (claim: {', '.join(sorted(missing))}; passage: {', '.join(sorted(q_nums))})"
            )
        for t in claim_words - q_toks:
            opp = _ANT.get(t, set()) & sent_toks
            if opp:
                signals.append(f"opposite term (claim: '{t}'; passage: '{sorted(opp)[0]}')")
        missing_ents = claim_ents - passage_toks
        if len(missing_ents) == 1 and len(claim_ents) >= 2 and word_cov >= 0.75:
            other = _entities(quote) - claim_ents
            if other:
                signals.append(
                    f"different name (claim: '{next(iter(missing_ents))}'; passage: '{sorted(other)[0]}')"
                )
        if signals:
            stance = "refutes"
        elif (
            all_cov >= SUPPORT_MIN
            and claim_nums <= numbers(quote)
            and ent_cov == 1.0
            # What is said about the subject must be (almost) fully present: a sentence that
            # shares every term except the key one ("tourism" vs "shipbuilding") must not support.
            and len(claim_pred - sent_toks) <= len(claim_pred) // 5
        ):
            stance = "supports"

    return PassageJudgement(
        candidate=cand,
        quote=quote,
        quote_start=q_start,
        quote_end=q_end,
        relevance=relevance,
        stance=stance,
        relevant=relevant,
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
            "Automatic contradiction detection is error-prone (on the FEVER dev benchmark about half of "
            "'contradicted' results were wrong); read the passage before relying on it."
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
                "support_min": SUPPORT_MIN,
                "entity_min": ENTITY_MIN,
                "predicate_min": PREDICATE_MIN,
            },
        },
    )
