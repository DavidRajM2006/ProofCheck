"""Contradiction signals for the stance step: opposites, word order, negation, figures and names.

Search (BM25) compares bags of words and ignores words such as "before" or "more". That is fine for
finding a passage, but not for judging it. This module therefore reads the original sentence again,
keeping word order, clauses and direction words. `text.STOPWORDS` and retrieval are not affected.

There is no parser here, only small patterns. When a pattern does not clearly apply, no contradiction
is reported, so the claim ends up as "insufficient evidence" instead of "contradicted".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.pipeline.text import STOPWORDS, stem

ANTONYMS: list[tuple[str, str]] = [
    ("largest", "smallest"), ("highest", "lowest"), ("tallest", "shortest"), ("longest", "shortest"),
    ("increase", "decrease"), ("increased", "decreased"), ("rose", "fell"), ("before", "after"), ("first", "last"),
    ("north", "south"), ("east", "west"), ("northern", "southern"), ("eastern", "western"), ("above", "below"),
    ("more", "less"), ("won", "lost"), ("alive", "dead"), ("open", "closed"), ("true", "false"),
    ("legal", "illegal"), ("oldest", "youngest"), ("deepest", "shallowest"), ("hottest", "coldest"),
    ("major", "minor"), ("maximum", "minimum"), ("inside", "outside"), ("start", "end"),
]
# Keyed by stem, because passages are compared by stem ("closed" -> "clos", "opened" -> "open").
_ANT: dict[str, set[str]] = {}
for _a, _b in ANTONYMS:
    _ANT.setdefault(stem(_a), set()).add(stem(_b))
    _ANT.setdefault(stem(_b), set()).add(stem(_a))

# These relate two things ("opened before the war"), so both sides must match to be opposites.
DIRECTION = frozenset({"before", "after", "above", "below", "more", "less"})

_MONTHS = frozenset(
    "january february march april may june july august september october november december".split()
)
_BE = frozenset("is are was were be been being".split())
_AUX = _BE | frozenset("has have had also later then first".split())
_ARTICLES = frozenset("a an the".split())
_PREPOSITIONS = frozenset(
    "in on at of by for with from to into onto over under during after before since until about against "
    "between through as near around above below within across behind along".split()
)
_CLAUSE_WORDS = frozenset(
    "and but yet while whereas although though which who whose because however".split()
)
_NEG_VERB = frozenset({"not", "never", "cannot"})  # negate the word that follows
# "was unable to win", "failed to win" and "refused to sign" negate the action that follows.
_NEG_IMPLIED = frozenset(
    "unable incapable failed fails fail failing refused refuses refuse uninterested unwilling declined".split()
)
_NEG_NOUN = frozenset({"no", "without", "neither", "nor", "none"})  # negate the noun phrase that follows
_PLACEHOLDERS = frozenset(
    stem(w) for w in "someone somebody something anyone anybody person people man woman thing nobody everyone".split()
)
# Spellings of common units. Figures in two different units are never compared (no conversion).
_UNITS = {
    stem(spelling): unit
    for unit, spellings in {
        "metre": "m metre metres meter meters", "kilometre": "km kilometre kilometres kilometer kilometers",
        "centimetre": "cm centimetre centimetres centimeter centimeters", "foot": "ft foot feet",
        "mile": "mi mile miles", "inch": "inch inches", "kilogram": "kg kilogram kilograms",
        "pound": "lb lbs pound pounds", "tonne": "tonne tonnes", "percent": "% percent",
    }.items()
    for spelling in spellings.split()
}
_UNIT_NAMES = frozenset(_UNITS.values())
_AT_LEAST = (("more", "than"), ("greater", "than"), ("at", "least"), ("over",))
_AT_MOST = (("less", "than"), ("fewer", "than"), ("at", "most"), ("up", "to"), ("under",))

_WORD_RE = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<suffix>(?:st|nd|rd|th|s)\b)?"
    r"|(?P<word>[^\W\d_]+(?:'[a-z]+)?)|(?P<punct>[,;:()\u2013\u2014%])"
)
_DATE_COMMA_RE = re.compile(r"(\b[A-Z][a-z]+ \d{1,2}) ?,(?= ?\d{4}\b)")


@dataclass(frozen=True)
class Word:
    raw: str
    low: str
    key: str  # stem or normalised number; "" for words that carry no content here
    clause: int
    suffix: str = ""
    is_num: bool = False
    glued: bool = False  # directly attached to the word before it by a hyphen ("Kerrow-1")

    @property
    def is_name(self) -> bool:
        return len(self.raw) > 1 and self.raw[0].isupper() and bool(self.key)


def words(text: str) -> list[Word]:
    """Words in order, each labelled with the clause it belongs to."""
    text = _DATE_COMMA_RE.sub(r"\1", text.replace("\u2019", "'"))
    out: list[Word] = []
    clause = 0
    for m in _WORD_RE.finditer(text):
        if m["punct"] and m["punct"] != "%":
            clause += 1
            continue
        if m["punct"]:
            out.append(Word("%", "%", "%", clause))
            continue
        glued = m.start() > 1 and text[m.start() - 1] == "-" and text[m.start() - 2].isalnum()
        if m["num"]:
            out.append(Word(m.group(), m["num"], m["num"].replace(",", ""), clause, m["suffix"] or "", True, glued))
            continue
        raw = m.group()
        low = raw.lower()
        if low in _CLAUSE_WORDS:
            clause += 1
        base = low.split("'")[0]
        key = "" if low in STOPWORDS and low not in DIRECTION else stem(base)
        out.append(Word(raw, low, key, clause, glued=glued))
    return out


def _content_index(ws: list[Word], i: int, step: int, clause: int | None = None) -> int | None:
    """Index of the next content word from i in the given direction."""
    i += step
    while 0 <= i < len(ws) and (clause is None or ws[i].clause == clause):
        if ws[i].key:
            return i
        i += step
    return None


# Opposites


def opposite_terms(claim: list[Word], quote: list[Word]) -> list[tuple[str, str]]:
    """(claim word, passage word) pairs that are opposites and are said about the same thing."""
    present = {w.key for w in quote}
    found = []
    for i, w in enumerate(claim):
        if w.key not in _ANT or w.key in present:
            continue
        p, n = _content_index(claim, i, -1), _content_index(claim, i, 1)
        before = claim[p].key if p is not None else None
        after = claim[n].key if n is not None else None
        for j, q in enumerate(quote):
            if q.key not in _ANT[w.key]:
                continue
            left = {x.key for x in quote[:j] if x.clause == q.clause}
            following = [x.key for x in quote[j + 1 :] if x.clause == q.clause and x.key][:2]
            ok_before, ok_after = before in left, after in following
            if w.key in DIRECTION:
                same_thing = (ok_before or before is None) and (ok_after or after is None)
            else:
                same_thing = ok_before or ok_after
            if same_thing:
                found.append((w.low, q.low))
                break
    return found


def missing_direction(claim: list[Word], quote: list[Word]) -> bool:
    """The claim says before/after/above/below/more/less and the passage does not."""
    present = {w.key for w in quote}
    for i, w in enumerate(claim):
        if w.key in DIRECTION and w.key not in present:
            # "more than 30": the figure rules handle this one.
            if i + 2 < len(claim) and claim[i + 1].low == "than" and claim[i + 2].is_num:
                continue
            return True
    return False


# Who did what


def _by_index(ws: list[Word], v: int) -> int | None:
    """Index of "by" in "acquired (in 2006) by X", if there is no name between."""
    for i in range(v + 1, min(v + 6, len(ws))):
        if ws[i].low == "by":
            return i
        if ws[i].is_name and ws[i].low not in _MONTHS:
            return None
    return None


def _claim_roles(claim: list[Word]) -> tuple[str, set[str], set[str]] | None:
    """(verb, doer names, receiver names) for "A verb B" and "B was verb by A"."""
    i = next((k for k, w in enumerate(claim) if w.is_name), None)
    if i is None or any(w.key for w in claim[:i]):
        return None
    subject = set()
    while i < len(claim) and (claim[i].is_name or claim[i].is_num):
        subject.add(claim[i].key)
        i += 1
    passive = False
    while i < len(claim) and (claim[i].low in _AUX or claim[i].low.endswith("ly")):
        passive |= claim[i].low in _BE
        i += 1
    if i + 1 >= len(claim) or not claim[i].key or claim[i].is_num or claim[i].is_name:
        return None
    if any(w.low in _ARTICLES for w in claim[i - 1 : i]):
        return None
    verb = claim[i].key
    if passive:
        by = _by_index(claim, i)
        if by is None:
            return None
        doer = {w.key for w in claim[by + 1 :] if w.is_name}
        return (verb, doer - subject, subject - doer) if doer else None
    if claim[i + 1].low in _PREPOSITIONS or claim[i + 1].is_num:
        return None  # no direct object: "opened in 1932"
    receiver = set()
    for w in claim[i + 1 :]:
        if w.low in _PREPOSITIONS:
            break
        if w.is_name:
            receiver.add(w.key)
    return verb, subject - receiver, receiver - subject


def roles_conflict(claim: list[Word], quote: list[Word]) -> bool:
    """True if the passage swaps who did it and who it was done to, or leaves that unclear."""
    roles = _claim_roles(claim)
    if roles is None:
        return False
    verb, doer, receiver = roles
    spots = [i for i, w in enumerate(quote) if w.key == verb and not w.is_name]
    if not spots:
        return bool(doer and receiver)
    for v in spots:
        by = _by_index(quote, v)
        k = v - 1
        while k >= 0 and quote[k].low.endswith("ly"):
            k -= 1
        passive = by is not None or (k >= 0 and quote[k].low in _BE)

        def side(names: set[str], v: int = v) -> int:
            at = [i for i, w in enumerate(quote) if w.key in names]
            return 0 if not at else (1 if min(at, key=lambda i: abs(i - v)) > v else -1)

        d, r = side(doer), side(receiver)
        if passive:
            d, r = -d, -r
        if d <= 0 and r >= 0:
            return False
    return True


# Negation

# "did not win" must match "won": the verb after a negation is in its base form.
_IRREGULAR = {
    past: base
    for base, pasts in {
        "win": "won", "write": "wrote written", "begin": "began begun", "become": "became", "build": "built",
        "buy": "bought", "come": "came", "find": "found", "get": "got", "give": "gave given", "go": "went gone",
        "hold": "held", "lead": "led", "leave": "left", "lose": "lost", "make": "made", "meet": "met",
        "run": "ran", "sell": "sold", "sing": "sang sung", "take": "took taken", "teach": "taught",
        "speak": "spoke spoken", "fight": "fought", "have": "had", "grow": "grew grown", "know": "knew known",
    }.items()
    for past in pasts.split()
}


def _base(key: str) -> str:
    """One form for "win"/"won" and "complete"/"complet" (the stem of "completed")."""
    key = _IRREGULAR.get(key, key)
    return key[:-1] if len(key) > 4 and key.endswith("e") else key


def _negated(ws: list[Word], other: set[str]) -> set[str]:
    """Words of `other` that are negated here. "1889, not 1890" negates 1890 only."""
    out: set[str] = set()
    for i, w in enumerate(ws):
        verbal = w.low in _NEG_VERB or w.low in _NEG_IMPLIED or w.low.endswith("n't")
        if not verbal and w.low not in _NEG_NOUN:
            continue
        if i and w.raw[0].isupper():
            continue  # part of a name or title ("Dr. No")
        scope = [x for x in ws[i + 1 :] if x.clause == w.clause]
        if any(x.low in ("until", "only") for x in scope):
            continue  # "did not open until 1990" says that it did open
        heads = [_base(x.key) for x in scope if x.key and not x.low.endswith("ly")]
        out |= set(heads[: 1 if verbal else 2]) & other
    return out


def negation(claim: list[Word], quote: list[Word]) -> tuple[bool, bool]:
    """(contradicts, blocks_support) for the claim's own statement."""
    claim_keys = {_base(w.key) for w in claim if w.key}
    quote_keys = [_base(w.key) for w in quote if w.key]
    in_claim = _negated(claim, claim_keys)
    in_quote = _negated(quote, claim_keys)
    only_quote = in_quote - in_claim
    # A word that is both negated and stated in the passage is ambiguous.
    if any(quote_keys.count(k) == 1 for k in only_quote) and not in_claim:
        return True, True
    if in_claim and not in_quote:
        return bool(in_claim & set(quote_keys)), True
    return False, bool(only_quote)


# Figures


@dataclass(frozen=True)
class Figure:
    value: str
    kind: str  # year | day | ordinal | decade | name | plain
    index: int
    clause: int
    unit: frozenset[str]  # what is counted or measured: the next two content words
    before: str | None  # the content word before it, ignoring other parts of a date
    bound: str = ""  # "min" for "more than 30", "max" for "less than 30"


def _ends_with(lead: tuple[str, ...], phrases: tuple[tuple[str, ...], ...]) -> bool:
    return any(lead[-len(p) :] == p for p in phrases)


def _within_bound(limit: Figure, value: Figure) -> bool:
    """45 is consistent with "more than 30"."""
    if not limit.bound:
        return False
    a, b = Decimal(limit.value), Decimal(value.value)
    return b >= a if limit.bound == "min" else b <= a


def _figures(ws: list[Word]) -> list[Figure]:
    out = []
    for i, w in enumerate(ws):
        if not w.is_num:
            continue
        prev = ws[i - 1] if i else None
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        same = prev is not None and prev.clause == w.clause
        if w.suffix == "s":
            kind = "decade"
        elif (same and prev.low in _MONTHS and len(w.key) <= 2) or (nxt and nxt.low in _MONTHS and len(w.key) <= 2):
            kind = "day"
        elif w.suffix:
            kind = "ordinal"
        elif w.glued or (same and prev.is_name and prev.low not in _MONTHS):
            kind = "name"  # "Apollo 11", "Kerrow-1"
        elif len(w.low) == 4 and w.low.isdigit() and 1000 <= int(w.low) <= 2100 and not (
            nxt and nxt.clause == w.clause and nxt.key in _UNITS
        ):
            kind = "year"
        else:
            kind = "plain"
        after = [_UNITS.get(x.key, x.key) for x in ws[i + 1 :] if x.clause == w.clause and x.key]
        before = next(
            (x.key for x in reversed(ws[:i]) if x.clause == w.clause and x.key and not x.is_num and x.low not in _MONTHS),
            None,
        )
        lead = tuple(x.low for x in ws[max(0, i - 2) : i] if x.clause == w.clause)
        bound = ""
        if kind == "plain":
            bound = "min" if _ends_with(lead, _AT_LEAST) else "max" if _ends_with(lead, _AT_MOST) else ""
        out.append(Figure(w.key, kind, i, w.clause, frozenset(after[:2]), before, bound))
    return out


def _same_value(a: Figure, b: Figure) -> bool:
    if a.value == b.value:
        return True
    if a.kind != "plain" or b.kind != "plain" or not a.unit & b.unit:
        return False
    # One figure is the other one rounded: 8849 and 8848.86. Never applied to years or dates.
    x, y = Decimal(a.value), Decimal(b.value)
    coarse, fine = (x, y) if x.as_tuple().exponent > y.as_tuple().exponent else (y, x)
    return fine.quantize(Decimal(1).scaleb(coarse.as_tuple().exponent), ROUND_HALF_UP) == coarse


def _comparable(c: Figure, q: Figure, claim_pred: set[str], claim_keys: set[str], quote: list[Word]) -> bool:
    """Do both figures describe the same thing?"""
    if c.kind != q.kind or c.kind in ("name", "decade"):
        return False
    if c.kind in ("plain", "ordinal"):
        if _within_bound(c, q) or _within_bound(q, c):
            return False
        c_measure, q_measure = c.unit & _UNIT_NAMES, q.unit & _UNIT_NAMES
        if c_measure and q_measure and c_measure != q_measure:
            return False
        if c.unit and q.unit:
            return bool(c.unit & q.unit)
        return c.before is not None and c.before == q.before
    # Dates: the same event must be dated.
    clause = q.clause
    if q.before is None:  # "In 1969, Apollo 11 landed ..."
        clause += 1
    elif q.before not in claim_keys:
        return False
    said = {w.key for w in quote if w.clause == clause}
    shared = len(claim_pred & said) / len(claim_pred) if claim_pred else 1.0
    return shared >= (0.5 if q.before is not None and q.before == c.before else 0.8)


def figures(claim: list[Word], quote: list[Word], claim_pred: set[str]) -> tuple[set[str], list[str], list[str]]:
    """(claim figures and units confirmed by the passage, claim figures contradicted, passage figures that differ)."""
    cf, qf = _figures(claim), _figures(quote)
    claim_keys = {w.key for w in claim if w.key}
    confirmed: set[str] = set()
    for c in cf:
        same = [q for q in qf if _same_value(c, q)]
        if same:
            confirmed.add(c.value)
            # "91 metres" and "91.4 m": the unit is found too, only spelled differently.
            units = {u for q in same for u in c.unit & q.unit & _UNIT_NAMES}
            confirmed |= {w.key for w in claim if _UNITS.get(w.key) in units}
    wrong: set[str] = set()
    instead: set[str] = set()
    for c in cf:
        if c.value in confirmed:
            continue
        others = [
            q.value for q in qf
            if q.value not in claim_keys and _comparable(c, q, claim_pred, claim_keys, quote)
        ]
        if others:
            wrong.add(c.value)
            instead.update(others)
    return confirmed, sorted(wrong), sorted(instead)


def other_years(claim: list[Word], quote: list[Word], claim_pred: set[str]) -> tuple[list[str], list[str]]:
    """Years in the claim that the sentence does not have, and the years it has instead.

    Weaker than `figures`: the sentence only has to share something that is said about the subject.
    """
    qf = _figures(quote)
    present = {q.value for q in qf}
    ours = sorted({c.value for c in _figures(claim) if c.kind == "year"} - present)
    theirs = sorted({q.value for q in qf if q.kind == "year"} - {w.key for w in claim})
    if not ours or not theirs or not claim_pred & {w.key for w in quote}:
        return [], []
    return ours, theirs


# Names


def _name_groups(ws: list[Word]) -> list[tuple[int, int]]:
    groups, i = [], 0
    while i < len(ws):
        j = i
        while j < len(ws) and ws[j].is_name and ws[j].clause == ws[i].clause:
            j += 1
        if j > i:
            groups.append((i, j))
        i = max(j, i + 1)
    return groups


def _slot(ws: list[Word], start: int, end: int) -> tuple | None:
    """The words that show which role a name fills, e.g. "born in ___" or "___ wrote"."""
    k = start - 1
    while k >= 0 and ws[k].clause == ws[start].clause and ws[k].low in _ARTICLES:
        k -= 1
    if k >= 0 and ws[k].clause == ws[start].clause:
        p = _content_index(ws, k + 1, -1, ws[start].clause)
        return ("after", ws[k].low, ws[p].key if p is not None else None)
    n = _content_index(ws, end - 1, 1, ws[start].clause)
    return ("subject", ws[n].key) if n is not None else None


def replaced_name(
    claim: list[Word], quote: list[Word], missing: set[str], claim_ents: set[str], loose: bool = False
) -> tuple[str, str] | None:
    """(claim name, passage name) if another name stands exactly where the claim has the missing one.

    All missing words must belong to one name ("Steven Spielberg"). With `loose`, only the word right
    before the name has to match ("in ___"); that is weaker evidence, and the learned model weighs it.
    """
    for a, b in _name_groups(claim):
        group = claim[a:b]
        keys = {w.key for w in group}
        if not missing or not missing <= keys or missing & _PLACEHOLDERS:
            continue
        if len(missing) > 1 and missing != keys:
            continue
        slot = _slot(claim, a, b)
        if slot is None:
            return None
        for c, d in _name_groups(quote):
            other = quote[c:d]
            if {w.key for w in other} & claim_ents:
                continue
            if (group[0].low in _MONTHS) != (other[0].low in _MONTHS):
                continue
            theirs = _slot(quote, c, d)
            if theirs == slot or (
                loose and theirs and slot[0] == theirs[0] == "after" and slot[1] == theirs[1] and slot[1] in _PREPOSITIONS
            ):
                return " ".join(w.low for w in group if w.key in missing), " ".join(w.low for w in other)
    return None


# Nationality

_NATIONALITIES = frozenset(
    "afghan albanian algerian american argentine argentinian armenian australian austrian azerbaijani bangladeshi "
    "belarusian belgian bolivian bosnian brazilian british bulgarian cambodian cameroonian canadian chilean chinese "
    "colombian croatian cuban cypriot czech danish dutch ecuadorian egyptian english estonian ethiopian filipino "
    "finnish french georgian german ghanaian greek haitian hungarian icelandic indian indonesian iranian iraqi irish "
    "israeli italian jamaican japanese jordanian kazakhstani kenyan korean kuwaiti latvian lebanese libyan lithuanian "
    "macedonian malaysian maltese mexican moroccan nepalese nigerian norwegian pakistani palestinian peruvian polish "
    "portuguese romanian russian saudi scottish senegalese serbian singaporean slovak slovenian somali spanish "
    "sudanese swedish swiss syrian taiwanese tanzanian thai tunisian turkish ugandan ukrainian uruguayan venezuelan "
    "vietnamese welsh yemeni zimbabwean".split()
)


def nationality_differs(claim: list[Word], quote: list[Word]) -> tuple[str, str] | None:
    """"X is a French singer" vs "X is an American singer": (claim word, passage word)."""

    def stated(ws: list[Word]) -> list[str]:
        """Nationalities in the description right after "is/was (a/an)", e.g. "is a British-American actor"."""
        be = next((i for i, w in enumerate(ws) if w.low in ("is", "was")), None)
        if be is None:
            return []
        i = be + 1
        while i < len(ws) and ws[i].low in _ARTICLES:
            i += 1
        out = []
        while i < len(ws) and ws[i].low in _NATIONALITIES:
            out.append(ws[i].low)
            i += 1
        return out

    ours, theirs = stated(claim), stated(quote)
    if len(ours) != 1 or not theirs or ours[0] in {w.low for w in quote}:
        return None
    return ours[0], theirs[0]
