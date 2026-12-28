"""Learn the weights in app/pipeline/stance_weights.json from FEVER train.

Never point this at the dev set. It samples a balanced set of train claims, split by evidence page into
"learn" and "check" (no page is in both), learns the weights and the cut-offs on "learn" only, and prints
the scores on both. Pure Python, about 4 minutes with 4 jobs. Run from backend/ in the Docker image
(needs fork):

  python -m scripts.train_stance --claims ../data/external/fever/train.jsonl \
      --wiki ../data/external/fever/train_closed_corpus.jsonl \
      --exclude ../data/external/fever/shared_task_dev.jsonl --jobs 4 --out weights.json
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import multiprocessing
import random
from pathlib import Path

from app.ingest.fever import decode_title, gold_evidence
from app.pipeline import features, stance
from app.pipeline.retrieval import BM25Index
from scripts.benchmark_fever import LABELS, f1_scores, iter_jsonl, load_sentences

NEI = "NOT ENOUGH INFO"
# On "learn". For "supported" this is what the first version of the rules reached there (0.78), so that
# more verdicts are not bought with less reliable ones.
MIN_PRECISION = {"SUPPORTS": 0.78, "REFUTES": 0.70}
SUPPORT_CUTOFFS = [x / 100 for x in range(20, 95, 5)]
CONTRADICT_CUTOFFS = [x / 100 for x in range(4, 50, 4)]
_STATE: dict = {}


def sample(claims: Path, exclude: Path, per_label: int, seed: int) -> list[dict]:
    """Balanced claims; two thirds "learn", one third "check". Claims that are also in dev are skipped."""
    rows = list(iter_jsonl(claims))
    random.Random(seed).shuffle(rows)
    seen = {r["claim"] for r in iter_jsonl(exclude)}
    third = lambda key: int(hashlib.md5(key.encode()).hexdigest(), 16) % 3 == 0  # noqa: E731
    need = {(s, lab): n for s, n in (("learn", per_label), ("check", per_label // 2)) for lab in LABELS}
    out = []
    for r in rows:
        if r["claim"] in seen:
            continue
        gold = {(p, s) for g in gold_evidence(r["evidence"]) for p, s in g}
        sides = {third(p) for p, _ in gold} if r["label"] != NEI else {third(r["claim"])}
        if len(sides) != 1:
            continue
        split = "check" if sides.pop() else "learn"
        if need[split, r["label"]] > 0:
            need[split, r["label"]] -= 1
            seen.add(r["claim"])
            out.append({"claim": r["claim"], "label": r["label"], "split": split, "gold": {f"{p}::{s}" for p, s in gold}})
    return out


def _compare_all(r: dict) -> list[tuple[features.Comparison, bool]]:
    sents = _STATE["sents"]
    ranked = _STATE["index"].search(r["claim"], 20)
    top = max((s for _, s in ranked), default=0.0) or 1.0
    out = []
    for key, s in ranked:
        cand = stance.PassageCandidate(key, "", "", sents[key][1], s, "bm25_local", title=decode_title(sents[key][0]))
        _, c = stance.compare_passage(r["claim"], cand, s / top)
        if c.values["words_found"] >= stance.WORDS_MIN:
            out.append((c, key in r["gold"]))
    return out


def fit(rows: list[list[float]], targets: list[float], l2: float = 1.0) -> list[float]:
    """Logistic regression by Newton's method."""
    d = len(rows[0])
    w = [0.0] * d
    for _ in range(12):
        grad = [-l2 * v for v in w]
        hess = [[l2 if i == j else 0.0 for j in range(d)] for i in range(d)]
        for x, t in zip(rows, targets):
            z = max(-30.0, min(30.0, sum(a * b for a, b in zip(w, x))))
            p = 1 / (1 + math.exp(-z))
            q = p * (1 - p)
            nz = [(i, v) for i, v in enumerate(x) if v]
            for a, (i, v) in enumerate(nz):
                grad[i] += (t - p) * v
                for j, u in nz[a:]:
                    hess[i][j] += q * v * u
        m = [[hess[min(i, j)][max(i, j)] for j in range(d)] + [grad[i]] for i in range(d)]
        for i in range(d):
            pivot = max(range(i, d), key=lambda k: abs(m[k][i]))
            m[i], m[pivot] = m[pivot], m[i]
            for k in range(d):
                if k != i and m[k][i]:
                    f = m[k][i] / m[i][i]
                    m[k] = [a - f * b for a, b in zip(m[k], m[i])]
        step = [m[i][d] / m[i][i] for i in range(d)]
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-5:
            break
    return w


def _learn(kind: str) -> dict:
    """A gold sentence of a claim with the right label is a positive example. Other sentences of that
    same claim are skipped, because they may support or contradict it too."""
    label = "SUPPORTS" if kind == "supports" else "REFUTES"
    rows, targets = [], []
    for r, comps in zip(_STATE["claims"], _STATE["comps"]):
        for c, is_gold in comps if r["split"] == "learn" else []:
            usable = not c.blocked if kind == "supports" else bool(c.reasons)
            if usable and (r["label"] != label or is_gold):
                rows.append(list(c.values.values()) + [1.0])
                targets.append(float(r["label"] == label))
    names = list(_STATE["names"])
    used = [i for i in range(len(names)) if any(x[i] for x in rows)]
    w = fit([[x[i] for i in used] + [1.0] for x in rows], targets)
    return {"bias": round(w[-1], 4), "weights": {names[i]: round(v, 4) for i, v in zip(used, w)}}


def _strength(kind: str, c: features.Comparison) -> float:
    """Clear cases are decided by the fixed rules, whatever the cut-off."""
    return 1.0 if c.clear == kind else features.score(kind, c.values)


def _verdict(best: tuple[float, float], s: float, c: float) -> str:
    sup, con = best[0] >= s, best[1] >= c
    return NEI if sup == con else "SUPPORTS" if sup else "REFUTES"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claims", type=Path, required=True)
    ap.add_argument("--wiki", type=Path, required=True)
    ap.add_argument("--exclude", type=Path, required=True, help="dev claims, only used to skip duplicates")
    ap.add_argument("--per-label", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    claims = sample(args.claims, args.exclude, args.per_label, args.seed)
    sents = load_sentences(args.wiki, None, 0, 13)
    _STATE.update(sents=sents, index=BM25Index([(k, v[1]) for k, v in sents.items()]))
    gc.freeze()
    fork = multiprocessing.get_context("fork")
    with fork.Pool(args.jobs) as pool:
        comps = pool.map(_compare_all, claims, chunksize=50)
    _STATE.clear()
    _STATE.update(claims=claims, comps=comps, names=next(c.values for cs in comps for c, _ in cs))
    with fork.Pool(2) as pool:
        learned = dict(zip(("supports", "contradicts"), pool.map(_learn, ("supports", "contradicts"))))
    features._WEIGHTS = learned
    best = [
        (
            max((_strength("supports", c) for c, _ in cs if not c.blocked), default=0.0),
            max((_strength("contradicts", c) for c, _ in cs if c.reasons), default=0.0),
        )
        for cs in comps
    ]

    def evaluate(split: str, s: float, c: float) -> dict:
        idx = [i for i, r in enumerate(claims) if r["split"] == split]
        return f1_scores([claims[i]["label"] for i in idx], [_verdict(best[i], s, c) for i in idx])

    options = [(evaluate("learn", s, c), s, c) for s in SUPPORT_CUTOFFS for c in CONTRADICT_CUTOFFS]
    allowed = [o for o in options if all(o[0]["per_class"][v]["precision"] >= p for v, p in MIN_PRECISION.items())]
    result, s, c = max(allowed, key=lambda o: o[0]["macro_f1"])
    learned["supports"]["cutoff"], learned["contradicts"]["cutoff"] = s, c
    learned["trained_on"] = f"FEVER train, {sum(r['split'] == 'learn' for r in claims)} balanced claims, seed {args.seed}"
    args.out.write_text(json.dumps(learned, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"cutoffs": [s, c], "learn": result, "check": evaluate("check", s, c)}, indent=2))


if __name__ == "__main__":
    main()
