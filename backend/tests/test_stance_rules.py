"""Regression tests for wrong verdicts of the rule-based stance checker.

Each group holds the reported example plus differently worded cases, so that a fix has to be general.
"""

from __future__ import annotations

import pytest

from app.pipeline.stance import PassageCandidate, assess_claim
from app.pipeline.text import STOPWORDS, content_tokens


def _judge(claim: str, passage: str, title: str = ""):
    return assess_claim(claim, [PassageCandidate("p", "s", "s", passage, 1.0, "bm25_local", title=title)], 5, 1)


def _stance(claim: str, passage: str, title: str = "") -> str:
    return _judge(claim, passage, title).stance


# 1. Opposites


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("The bridge opened before the war.", "The bridge opened after the war."),
        ("The treaty was signed after the election.", "The treaty was signed before the election."),
        ("Morse code is less sensitive to poor signal conditions.", "Morse code is more sensitive to poor signal conditions."),
        ("Copper is more reactive than zinc.", "Copper is less reactive than zinc."),
        ("The village lies above the dam.", "The village lies below the dam."),
        ("The north gate is open to visitors.", "The north gate is closed to visitors."),
        ("The mine closed in 1950.", "The mine opened in 1950."),
    ],
)
def test_opposites_refute(claim, passage):
    j = _judge(claim, passage)
    assert j.stance == "REFUTES"
    assert any("opposite term" in s for s in j.passages[0].signals)


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("The bridge opened before the war.", "The bridge opened before the war."),
        ("The bridge opened before the war.", "After years of delays, the bridge opened before the war."),
        ("The mine closed in 1950.", "The mine opened in 1900 and closed in 1950."),
    ],
)
def test_same_direction_still_supports(claim, passage):
    assert _stance(claim, passage) == "SUPPORTS"


def test_direction_word_missing_from_passage_does_not_support():
    assert _stance("The bridge opened before the war.", "The bridge opened during the war.") == "INSUFFICIENT"


def test_opposite_about_something_else_does_not_refute():
    # "after" belongs to another part of the sentence, not to the opening.
    assert _stance("The bridge opened before the war.", "The bridge opened in spring and was repaired after the war.") != "REFUTES"


def test_retrieval_tokens_are_unchanged():
    # The direction words matter for stance only; BM25 must keep ignoring them.
    assert {"before", "after", "above", "below", "more"} <= STOPWORDS
    assert content_tokens("The bridge opened before the war, above and below, more closed.") == ["bridge", "open", "war", "clos"]


# 2. Who did what


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("Google acquired YouTube.", "YouTube acquired Google."),
        ("Brazil defeated Germany.", "Germany defeated Brazil."),
        ("Google acquired YouTube.", "Google was acquired by YouTube."),
        ("Google was acquired by YouTube.", "Google acquired YouTube."),
        ("Anna Bell taught Carl Dorn.", "Carl Dorn taught Anna Bell."),
        ("Google acquired YouTube in 2006.", "In 2006, YouTube acquired Google."),
    ],
)
def test_swapped_roles_abstain(claim, passage):
    assert _stance(claim, passage) == "INSUFFICIENT"


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("Google acquired YouTube.", "Google acquired YouTube."),
        ("Google acquired YouTube.", "YouTube was acquired by Google."),
        ("YouTube was acquired by Google.", "Google acquired YouTube."),
        ("Google acquired YouTube.", "In 2006, Google acquired YouTube for a large sum."),
        ("Marsk is the capital of Veloria.", "The capital of Veloria is Marsk."),
    ],
)
def test_same_roles_support(claim, passage):
    assert _stance(claim, passage) == "SUPPORTS"


# 3a. Negation scope


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("The Eiffel Tower was completed in 1889.", "The Eiffel Tower was completed in 1889, not 1890."),
        ("Lena Voss was born in Marsk.", "Lena Voss was born in Marsk, not in Orlen."),
        ("The canal links two seas.", "The canal links two seas, yet ships cannot pass without a pilot."),
        ("Morse code is less sensitive to poor signal conditions.",
         "Compared to voice, Morse code is less sensitive to poor signal conditions, yet still comprehensible to humans without a decoding device."),
    ],
)
def test_negation_of_something_else_does_not_refute(claim, passage):
    assert _stance(claim, passage) == "SUPPORTS"


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("The canal links two seas.", "The canal does not link two seas."),
        ("The tower was completed in 1889.", "The tower was not completed in 1889."),
        ("Pell Island has permanent residents.", "Pell Island has no permanent residents."),
        ("The comet was never observed again.", "The comet was observed again."),
        ("The tower was completed in 1890.", "The tower was completed in 1889, not 1890."),
    ],
)
def test_negated_statement_still_refutes(claim, passage):
    assert _stance(claim, passage) == "REFUTES"


# 3b. Numbers


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("Everest is 8,849 m tall.", "Everest is 8848.86 m tall."),
        ("Everest is 8848.86 m tall.", "Everest is 8,849 m tall."),
        ("The river is 12.5 km long.", "The river is 12.48 km long."),
        ("The hill is 91 metres high.", "The hill is 91.4 m high."),
    ],
)
def test_rounded_figures_agree(claim, passage):
    assert _stance(claim, passage) == "SUPPORTS"


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("The bridge is 300 metres long.", "The bridge opened in 1932 and is long, with 4 lanes."),
        ("The stadium was built in 1960.", "The stadium was built with 45,000 seats."),
        ("The festival was founded in 1987.", "The festival was founded by 3 brothers."),
        ("The museum has 40 rooms.", "The museum has rooms on 3 floors."),
        # Different units, and a figure that agrees with "more than" / "at least".
        ("The hill is 300 feet high.", "The hill is 91 metres high."),
        ("The film earned more than 30 million dollars.", "The film earned 45 million dollars."),
        ("The film earned 45 million dollars.", "The film earned at least 30 million dollars."),
        ("Night Harbour 2 was directed by someone.", "Night Harbour was directed by a winner of the 10th Film Awards."),
        ("Despicable Me 2 was directed by someone.",
         "He is best known for co-directing, with Chris Renaud, the films in the Despicable Me franchise, and as the "
         "voice of the Minions, which won him the Kids Family Award at the 10th Seiyu Awards."),
    ],
)
def test_figure_about_something_else_abstains(claim, passage):
    assert _stance(claim, passage) == "INSUFFICIENT"


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("Marie Curie won the Nobel Prize in 1903.", "Marie Curie won the Nobel Prize in 1911."),
        ("The bridge is 300 metres long.", "The bridge is 450 metres long."),
        ("The river is 12 km long.", "The river is 12.9 km long."),
        ("The museum has 40 rooms.", "The museum has 25 rooms."),
        ("The film earned more than 30 million dollars.", "The film earned 20 million dollars."),
        ("The tower was completed in 1889.", "The tower was completed in 1890."),
        ("The stadium was built in 1960.", "The stadium was built in March 1974 with 45,000 seats."),
    ],
)
def test_real_figure_contradictions_refute(claim, passage):
    j = _judge(claim, passage)
    assert j.stance == "REFUTES"
    assert any("figure differs" in s for s in j.passages[0].signals)


# 3c. Names


@pytest.mark.parametrize(
    ("claim", "passage", "title"),
    [
        ("Despicable Me 2 was directed by someone.", "Despicable Me 2 was directed by Pierre Coffin and Chris Renaud.", ""),
        ("Night Harbour was written by a person.", "Night Harbour was written by Ana Kerrow.", ""),
        ("Somebody Famous directed Night Harbour.", "Night Harbour was directed by Ana Kerrow.", ""),
        # Another name in the sentence, but not in the role the claim is about.
        ("Lena Voss was born in Marsk.", "Lena Voss was born in 1871 and later met Carl Dorn.", ""),
        ("Lena Voss married Carl.", "Lena Voss married in Orlen.", ""),
    ],
)
def test_no_specific_or_comparable_name_abstains(claim, passage, title):
    assert _stance(claim, passage, title) == "INSUFFICIENT"


@pytest.mark.parametrize(
    ("claim", "passage"),
    [
        ("Lena Voss was born in Marsk.", "Lena Voss was born in Orlen."),
        ("Night Harbour was directed by Carl.", "Night Harbour was directed by Ana Kerrow."),
        ("The capital city of Veloria is Orlen.", "The capital city of Veloria is Marsk."),
    ],
)
def test_replaced_name_in_same_role_refutes(claim, passage):
    j = _judge(claim, passage)
    assert j.stance == "REFUTES"
    assert any("different name" in s for s in j.passages[0].signals)
