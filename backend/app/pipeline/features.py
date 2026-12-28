"""How a claim relates to one passage: clear-cut rules first, then a small learned model for the rest.

Clear cases (nearly every word present, or a direct contradiction) are decided by fixed rules, so they work
for any document. The model can only add verdicts that those rules miss. That matters because it was trained
on Wikipedia, where page titles help a lot; an uploaded file may have a title that says nothing.

The model is two logistic regressions (one for "supports", one for "contradicts"): each feature is
multiplied by a learned weight, and the sum is compared with a cut-off. The weights are in
`stance_weights.json` and can be read directly. They were learned from FEVER train only
(`scripts/train_stance.py`).

Every feature compares the claim with the passage. Features of the claim alone (such as "the claim
contains 'not'") are left out on purpose: in FEVER they predict the label without reading any evidence.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from app.pipeline import signals as sig
from app.pipeline.text import content_tokens, stem

RELEVANCE_MIN = 0.45  # fraction of claim terms (excluding numbers) found in the passage sentence
ENTITY_MIN = 0.5  # fraction of claim names that must appear for the passage to be on-topic
SAID_MIN = 0.5  # fraction of what is said about the names that the sentence must share, for a clear verdict
SUPPORT_MIN = 0.8  # fraction of all claim terms required for clear support

_SYNONYMS = [
    "film films movie movies picture",
    "star stars starred starring act acts acted acting actor actress play plays played appear appears appeared "
    "appearance role cast portray portrayed performer performed",
    "direct directed director directing",
    "write wrote written writes writer writing author authored novelist",
    "born birth birthday",
    "die died dies death",
    "marry married marries wife husband spouse marriage",
    "release released releases premiere premiered published publish aired airs debuted debut",
    "sing sang sings singer sung vocalist",
    "win won wins winner winning awarded received recipient",
    "found founded founder establish established formed form created creator create creates started began",
    "located location situated lies",
    "company firm corporation business",
    "show series program programme sitcom television tv",
    "band group",
    "book novel",
    "song single track",
    "career profession professional professionally",
    "city town",
    "country nation state",
    "produce produced producer producing production",
    "big large largest biggest",
]
_GROUP: dict[str, set[int]] = {}
for _i, _g in enumerate(_SYNONYMS):
    for _w in _g.split():
        _GROUP.setdefault(stem(_w), set()).add(_i)


def related(a: str, b: str) -> bool:
    """Same word family ("comedy"/"comedian") or a listed synonym."""
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]:
        return True
    return bool(_GROUP.get(a, set()) & _GROUP.get(b, set()))


@dataclass
class Comparison:
    """Everything the stance step needs to know about one claim and one quoted sentence."""

    values: dict[str, float]
    reasons: list[str]  # contradiction signals, in words
    blocked: bool  # swapped roles, unclear negation, missing figure...: must not support
    clear: str | None  # "supports" or "contradicts" if the fixed rules are enough


def compare(
    claim: str, quote: str, title: str, passage_toks: set[str], claim_ents: set[str], bm25_norm: float
) -> Comparison:
    claim_seq, quote_seq = sig.words(claim), sig.words(quote)
    claim_all = set(content_tokens(claim))
    claim_words = {t for t in claim_all if not t[0].isdigit()}
    pred = claim_words - claim_ents
    sent = set(content_tokens(quote))
    title_toks = set(content_tokens(title.split("(")[0]))

    negation_differs, negation_unclear = sig.negation(claim_seq, quote_seq)
    confirmed, wrong, instead = sig.figures(claim_seq, quote_seq, pred)
    opposites = sig.opposite_terms(claim_seq, quote_seq)
    roles = sig.roles_conflict(claim_seq, quote_seq)
    direction = sig.missing_direction(claim_seq, quote_seq)
    nationality = sig.nationality_differs(claim_seq, quote_seq)
    figures = {t for t in claim_all if t[0].isdigit()}
    title_figures = {t for t in title_toks if t[0].isdigit()}

    missing = {t for t in pred if t not in sent and t not in confirmed}
    near = {t for t in missing if any(related(t, s) for s in sent)}
    far = missing - near
    missing_ents = claim_ents - passage_toks
    subject = bool(title_toks) and title_toks <= claim_all
    replaced = sig.replaced_name(claim_seq, quote_seq, missing_ents, claim_ents) if len(claim_ents) >= 2 else None
    # Weaker signs, used only on a page about the claim's subject.
    maybe_replaced = (
        sig.replaced_name(claim_seq, quote_seq, missing_ents, claim_ents, loose=True)
        if subject and not replaced and len(claim_ents) >= 2
        else None
    )
    years, other_years = sig.other_years(claim_seq, quote_seq, pred) if subject and not wrong else ([], [])

    reasons = []
    if negation_differs:
        reasons.append("negation differs between claim and passage")
    if wrong:
        reasons.append(f"figure differs (claim: {', '.join(wrong)}; passage: {', '.join(instead)})")
    reasons += [f"opposite term (claim: '{a}'; passage: '{b}')" for a, b in opposites]
    if nationality:
        reasons.append(f"different nationality (claim: '{nationality[0]}'; passage: '{nationality[1]}')")
    elif replaced or maybe_replaced:
        ours, theirs = replaced or maybe_replaced
        reasons.append(f"different name (claim: '{ours}'; passage: '{theirs}')")
    if years:
        reasons.append(f"figure differs (claim: {', '.join(years)}; passage: {', '.join(other_years)})")

    # Longest common subsequence: are the shared words in the same order?
    a = [w.key for w in claim_seq if w.key]
    b = [w.key for w in quote_seq if w.key]
    row = [0] * (len(b) + 1)
    for x in a:
        diag = 0
        for j, y in enumerate(b, 1):
            diag, row[j] = row[j], diag + 1 if x == y else max(row[j], row[j - 1])

    n = max(1, len(claim_all))
    np_ = max(1, len(pred))
    values = {
        "words_found": len(claim_words & (sent | (claim_ents & passage_toks))) / max(1, len(claim_words)),
        "said_found": len(pred & sent) / np_,
        "said_related": len(near) / np_,
        "said_missing": min(len(far), 4) / 4,
        "nothing_said_missing": float(not missing),
        "only_related_missing": float(bool(missing) and not far),
        "one_missing": float(len(far) == 1),
        "names_missing": min(len(missing_ents), 3) / 3,
        "names_all_found": float(not missing_ents),
        "names_in_sentence": len(claim_ents & sent) / max(1, len(claim_ents)),
        "same_order": row[-1] / max(1, len(a)),
        "title_is_subject": float(subject),
        "title_shares_name": len(title_toks & claim_all) / max(1, len(title_toks)),
        "subject_and_said": float(subject) * len(pred & sent) / np_,
        "figures_found": float(bool(figures) and figures <= (confirmed | title_figures)),
        "figures_missing": float(bool(figures - confirmed - title_figures)),
        "search_score": bm25_norm,
        "sentence_length": min(len(b), 40) / 40,
        "claim_length": min(n, 12) / 12,
        "negation_differs": float(negation_differs),
        "figure_differs": float(bool(wrong)),
        "opposite": float(bool(opposites)),
        "name_differs": float(bool(replaced)),
        "name_may_differ": float(bool(maybe_replaced)),
        "year_may_differ": float(bool(years)),
        "nationality_differs": float(bool(nationality)),
        "roles_unclear": float(roles),
    }
    # Placeholders ("someone") say that some name exists; the passage cannot confirm the word itself.
    placeholder = any(t in sig._PLACEHOLDERS for t in far)
    blocked = bool(
        roles or negation_unclear or direction or reasons or placeholder or (figures - confirmed - title_figures)
    )
    if roles:
        reasons = []

    clear = None
    found = values["words_found"]
    names_found = 1 - len(missing_ents) / max(1, len(claim_ents))
    if found >= RELEVANCE_MIN and names_found >= ENTITY_MIN and (values["said_found"] >= SAID_MIN or not pred):
        strong = negation_differs or wrong or opposites or (replaced and len(missing_ents) == 1 and found >= 0.75)
        if strong and reasons:
            clear = "contradicts"
        elif not blocked and not missing_ents and len(missing) <= len(pred) // 5:
            covered = claim_all & (sent | (claim_ents & passage_toks) | confirmed)
            if figures <= confirmed and len(covered) / n >= SUPPORT_MIN:
                clear = "supports"
    return Comparison(values, reasons, blocked, clear)


_WEIGHTS = json.loads((Path(__file__).with_name("stance_weights.json")).read_text(encoding="utf-8"))


def verdict(c: Comparison) -> str | None:
    """"supports", "contradicts" or None."""
    if c.clear:
        return c.clear
    if c.reasons:
        return "contradicts" if score("contradicts", c.values) >= cutoff("contradicts") else None
    return "supports" if not c.blocked and score("supports", c.values) >= cutoff("supports") else None


def score(kind: str, values: dict[str, float]) -> float:
    """Learned score between 0 and 1. Used only against a cut-off; it is not a calibrated confidence."""
    w = _WEIGHTS[kind]
    z = w["bias"] + sum(w["weights"].get(k, 0.0) * v for k, v in values.items())
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def cutoff(kind: str) -> float:
    return _WEIGHTS[kind]["cutoff"]
