"""The learned part of the stance step: what it may add, and what it must never do."""

from __future__ import annotations

import json

import pytest

from app.pipeline import features
from app.pipeline.stance import PassageCandidate, assess_claim


def _judge(claim: str, passage: str, title: str = ""):
    return assess_claim(claim, [PassageCandidate("p", "s", "s", passage, 1.0, "bm25_local", title=title)], 5, 1)


@pytest.mark.parametrize(
    ("claim", "passage", "title", "reason"),
    [
        ("Lena Voss failed to win the Marsk Prize.", "Lena Voss won the Marsk Prize in 1950.", "Lena Voss", "negation"),
        ("Night Harbour was directed by Peter Lang.", "Night Harbour was directed by Ana Kerrow.", "Night Harbour", "different name"),
        ("Lena Voss is a French singer.", "Lena Voss is an Austrian singer and songwriter.", "Lena Voss", "different nationality"),
    ],
)
def test_new_signals_refute_and_say_why(claim, passage, title, reason):
    j = _judge(claim, passage, title)
    assert j.stance == "REFUTES"
    assert any(reason in s for s in j.passages[0].signals)


@pytest.mark.parametrize(
    ("claim", "passage", "title"),
    [
        ("Lena Voss is a French singer.", "Lena Voss is a French-Austrian singer.", "Lena Voss"),
        ("Lena Voss is a singer.", "Lena Voss is an Austrian singer.", "Lena Voss"),
        ("Lena Voss failed to win the Marsk Prize.", "Lena Voss failed to win the Marsk Prize in 1950.", "Lena Voss"),
    ],
)
def test_new_signals_do_not_fire_when_facts_agree(claim, passage, title):
    assert _judge(claim, passage, title).stance != "REFUTES"


def test_related_word_can_support():
    j = _judge("Lena Voss acted in the movie Night Harbour.", "Lena Voss starred in the film Night Harbour.", "Lena Voss")
    assert j.stance == "SUPPORTS"


@pytest.mark.parametrize("title", ["", "scan_0042.txt", "Quarterly report"])
def test_clear_cases_do_not_depend_on_the_title(title):
    # The model learned from Wikipedia titles; an uploaded file has no useful title.
    assert _judge("The plant employs 420 people.", "The plant employs 420 people.", title).stance == "SUPPORTS"
    assert _judge("The plant employs 420 people.", "The plant employs 310 people.", title).stance == "REFUTES"


def test_every_contradiction_names_a_reason():
    # A high score alone must never contradict a claim.
    values = dict.fromkeys(features._WEIGHTS["contradicts"]["weights"], 1.0)
    assert features.verdict(features.Comparison(values, [], True, None)) is None


def test_blocked_passages_never_support():
    values = dict.fromkeys(features._WEIGHTS["supports"]["weights"], 1.0)
    assert features.score("supports", values) > features.cutoff("supports")
    assert features.verdict(features.Comparison(values, [], True, None)) is None


def test_weights_use_known_features_and_were_not_learned_from_dev():
    c = features.compare("Lena Voss sings.", "Lena Voss sings.", "", {"lena", "voss", "sing"}, {"lena", "voss"}, 1.0)
    for kind in ("supports", "contradicts"):
        assert set(features._WEIGHTS[kind]["weights"]) <= set(c.values)
    assert "train" in features._WEIGHTS["trained_on"] and "dev" not in json.dumps(features._WEIGHTS)
