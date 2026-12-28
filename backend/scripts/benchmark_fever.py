"""FEVER evidence-retrieval and stance benchmark for the local (BM25 + rule-based) pipeline.

Metrics
- Retrieval (verifiable claims with gold evidence): sentence Recall@k (any gold sentence in the
  top k), full-evidence-set Recall@k (some complete gold set within top k), and MRR of the first
  gold sentence.
- Stance: accuracy and macro-F1 over SUPPORTS / REFUTES / NOT ENOUGH INFO.
  ProofCheck's MIXED and INSUFFICIENT both map to NOT ENOUGH INFO (abstention).
- Abstention: correct-abstention rate on NEI claims, over-abstention rate on verifiable claims.

The full FEVER wiki dump (~5.4M pages) does not fit a pure-Python in-memory index; use
--restrict-to-gold-pages with --distractor-pages N for a closed-corpus setting. This makes
retrieval EASIER than open-corpus FEVER; always report which setting was used.

Usage (from backend/):
  python -m scripts.benchmark_fever --wiki ../data/samples/fever/wiki-pages-sample.jsonl \
      --claims ../data/samples/fever/claims-sample.jsonl --out ../docs/benchmark_results/sample.md
"""

from __future__ import annotations

import argparse
import gc
import json
import multiprocessing
import random
import sys
import time
from collections import Counter
from pathlib import Path

from app.ingest.fever import decode_title, gold_evidence, parse_wiki_lines
from app.pipeline.retrieval import BM25Index
from app.pipeline.stance import PassageCandidate, assess_claim

LABELS = ("SUPPORTS", "REFUTES", "NOT ENOUGH INFO")


def iter_jsonl(path: Path):
    files = sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    for f in files:
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)


def load_claims(path: Path, limit: int | None) -> list[dict]:
    out = []
    for rec in iter_jsonl(path):
        out.append(rec)
        if limit and len(out) >= limit:
            break
    return out


def load_sentences(path: Path, keep: set[str] | None, distractors: int, seed: int) -> dict[str, tuple[str, str]]:
    """Return {passage_key: (page_id, sentence_text)} with passage_key = 'page::sid'."""
    rng = random.Random(seed)
    sents: dict[str, tuple[str, str]] = {}
    reservoir: list[dict] = []
    seen = 0
    for rec in iter_jsonl(path):
        pid = rec.get("id")
        if not pid:
            continue
        if keep is None or pid in keep:
            for sid, s in parse_wiki_lines(rec.get("lines", "")):
                sents[f"{pid}::{sid}"] = (pid, s)
        elif distractors:
            seen += 1
            if len(reservoir) < distractors:
                reservoir.append(rec)
            else:
                j = rng.randrange(seen)
                if j < distractors:
                    reservoir[j] = rec
    for rec in reservoir:
        for sid, s in parse_wiki_lines(rec.get("lines", "")):
            sents[f"{rec['id']}::{sid}"] = (rec["id"], s)
    return sents


def f1_scores(gold: list[str], pred: list[str]) -> dict:
    per = {}
    for lab in LABELS:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold, pred) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold, pred) if g == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        per[lab] = {"precision": prec, "recall": rec, "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0, "support": tp + fn}
    present = [lab for lab in LABELS if per[lab]["support"]]
    macro = sum(per[lab]["f1"] for lab in present) / len(present) if present else 0.0
    return {"per_class": per, "macro_f1": macro}


# Shared with worker processes by fork (read-only after it is set).
_STATE: dict = {}


def _evaluate_claim(c: dict) -> dict:
    """Retrieve and judge one claim. Independent of every other claim, so it can run in any process."""
    sents, ks = _STATE["sents"], _STATE["ks"]
    ranked = _STATE["index"].search(c["claim"], _STATE["max_k"])
    keys = [k for k, _ in ranked]
    gsets = gold_evidence(c.get("evidence"))
    retrieval = None
    if c["label"] != "NOT ENOUGH INFO" and gsets:
        gold_keys = {f"{p}::{s}" for g in gsets for p, s in g}
        first = next((i for i, k in enumerate(keys) if k in gold_keys), None)
        retrieval = {
            "rr": 1.0 / (first + 1) if first is not None else 0.0,
            "any": {k: bool(set(keys[:k]) & gold_keys) for k in ks},
            "full": {k: any({f"{p}::{s}" for p, s in g} <= set(keys[:k]) for g in gsets) for k in ks},
        }
    cands = [
        PassageCandidate(
            passage_id=key, source_id=sents[key][0], source_key=sents[key][0], text=sents[key][1],
            retrieval_score=score, retrieval_method="bm25_local", has_date=False,
            title=decode_title(sents[key][0]),
        )
        for key, score in ranked[: _STATE["candidates"]]
    ]
    j = assess_claim(c["claim"], cands, top_k=5, corpus_sources=_STATE["pages"])
    pred = j.stance if j.stance in ("SUPPORTS", "REFUTES") else "NOT ENOUGH INFO"
    row = {"id": c.get("id"), "claim": c["claim"], "gold": c["label"], "pred": pred, "proofcheck_stance": j.stance, "coverage": j.coverage}
    return {"retrieval": retrieval, "row": row}


def _evaluate(claims: list[dict], jobs: int) -> list[dict]:
    """Results in claim order. More jobs only changes speed, never the numbers."""
    if jobs <= 1:
        return [_evaluate_claim(c) for c in claims]
    if "fork" not in multiprocessing.get_all_start_methods():
        raise SystemExit("--jobs > 1 needs an OS with fork (Linux, macOS or the Docker image); use --jobs 1 here")
    gc.freeze()  # keep the shared index out of the children's garbage collector
    with multiprocessing.get_context("fork").Pool(jobs) as pool:
        return pool.map(_evaluate_claim, claims, chunksize=50)


def run(args: argparse.Namespace) -> dict:
    t0 = time.time()
    claims = load_claims(args.claims, args.limit)
    keep = None
    if args.restrict_to_gold_pages:
        keep = {p for c in claims for s in gold_evidence(c.get("evidence")) for p, _ in s}
    sents = load_sentences(args.wiki, keep, args.distractor_pages, args.seed)
    index = BM25Index([(k, v[1]) for k, v in sents.items()])
    ks = sorted({int(k) for k in args.k.split(",")})
    max_k = max(ks + [args.candidates])

    pages = len({v[0] for v in sents.values()})
    _STATE.update(sents=sents, index=index, ks=ks, max_k=max_k, candidates=args.candidates, pages=pages)
    results = _evaluate([c for c in claims if c.get("label") in LABELS], args.jobs)

    rows = [r["row"] for r in results]
    gold_labels = [r["gold"] for r in rows]
    pred_labels = [r["pred"] for r in rows]
    retrieved = [r["retrieval"] for r in results if r["retrieval"] is not None]
    n_ret = len(retrieved)
    rr_total = sum(r["rr"] for r in retrieved)
    hits_any = {k: sum(r["any"][k] for r in retrieved) for k in ks}
    hits_full = {k: sum(r["full"][k] for r in retrieved) for k in ks}

    n = len(gold_labels)
    nei = [p for g, p in zip(gold_labels, pred_labels) if g == "NOT ENOUGH INFO"]
    ver = [p for g, p in zip(gold_labels, pred_labels) if g != "NOT ENOUGH INFO"]
    confusion = {g: {p: sum(1 for a, b in zip(gold_labels, pred_labels) if a == g and b == p) for p in LABELS} for g in LABELS}
    f1 = f1_scores(gold_labels, pred_labels)
    return {
        "setting": {
            "claims_file": str(args.claims.name),
            "wiki": str(args.wiki.name),
            "restrict_to_gold_pages": args.restrict_to_gold_pages,
            "distractor_pages": args.distractor_pages,
            "indexed_sentences": len(sents),
            "indexed_pages": pages,
            "claims_evaluated": n,
            "label_distribution": dict(Counter(gold_labels)),
            "candidates_per_claim": args.candidates,
        },
        "retrieval": {
            "claims_with_gold_evidence": n_ret,
            **{f"sentence_recall@{k}": hits_any[k] / n_ret if n_ret else None for k in ks},
            **{f"full_set_recall@{k}": hits_full[k] / n_ret if n_ret else None for k in ks},
            "mrr": rr_total / n_ret if n_ret else None,
        },
        "stance": {
            "accuracy": sum(g == p for g, p in zip(gold_labels, pred_labels)) / n if n else None,
            "macro_f1": f1["macro_f1"],
            "per_class": f1["per_class"],
            "confusion_gold_rows_pred_cols": confusion,
        },
        "abstention": {
            "correct_abstention_rate_on_nei": (sum(p == "NOT ENOUGH INFO" for p in nei) / len(nei)) if nei else None,
            "over_abstention_rate_on_verifiable": (sum(p == "NOT ENOUGH INFO" for p in ver) / len(ver)) if ver else None,
        },
        "runtime_s": round(time.time() - t0, 2),
        "predictions": rows,
    }


def to_markdown(r: dict, title: str) -> str:
    s, ret, st, ab = r["setting"], r["retrieval"], r["stance"], r["abstention"]
    fmt = lambda v: "n/a" if v is None else f"{v:.3f}"  # noqa: E731
    lines = [f"# {title}", "", "Generated by `scripts/benchmark_fever.py`. Numbers below were produced by running the script; they are not estimates.", "",
             "## Setting", ""]
    lines += [f"- {k}: {v}" for k, v in s.items()]
    lines += ["", "## Retrieval", ""] + [f"- {k}: {fmt(v) if isinstance(v, float) or v is None else v}" for k, v in ret.items()]
    lines += ["", "## Stance", "", f"- accuracy: {fmt(st['accuracy'])}", f"- macro-F1: {fmt(st['macro_f1'])}", "",
              "| class | precision | recall | F1 | support |", "|---|---|---|---|---|"]
    for lab, v in st["per_class"].items():
        lines.append(f"| {lab} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1'])} | {v['support']} |")
    lines += ["", "Confusion (rows = gold, columns = predicted):", "", "| gold \\ pred | " + " | ".join(LABELS) + " |", "|---" * (len(LABELS) + 1) + "|"]
    for g, row in st["confusion_gold_rows_pred_cols"].items():
        lines.append(f"| {g} | " + " | ".join(str(row[p]) for p in LABELS) + " |")
    lines += ["", "## Abstention", ""] + [f"- {k}: {fmt(v)}" for k, v in ab.items()]
    lines += ["", "## Per-claim predictions", "", "| id | gold | predicted | ProofCheck stance | claim |", "|---|---|---|---|---|"]
    for p in r["predictions"][:200]:
        lines.append(f"| {p['id']} | {p['gold']} | {p['pred']} | {p['proofcheck_stance']} | {p['claim']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wiki", type=Path, required=True, help="wiki-pages JSONL file or directory")
    ap.add_argument("--claims", type=Path, required=True, help="FEVER claims JSONL")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--k", default="1,5,10")
    ap.add_argument("--candidates", type=int, default=20)
    ap.add_argument("--restrict-to-gold-pages", action="store_true")
    ap.add_argument("--distractor-pages", type=int, default=0)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--jobs", type=int, default=1, help="worker processes; does not change the numbers")
    ap.add_argument("--title", default="FEVER benchmark results")
    ap.add_argument("--out", type=Path, default=None, help="write a Markdown report here")
    ap.add_argument("--json", type=Path, default=None, help="write raw JSON results here")
    args = ap.parse_args(argv)
    result = run(args)
    summary = {k: v for k, v in result.items() if k != "predictions"}
    json.dump(summary, sys.stdout, indent=2)
    print()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(to_markdown(result, args.title), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
