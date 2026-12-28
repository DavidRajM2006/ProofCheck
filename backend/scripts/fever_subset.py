"""Build a closed-corpus FEVER subset: every page cited as gold evidence by the claims file,
plus N randomly sampled distractor pages (reservoir sampling, fixed seed).

Standard library only, so it can run outside the backend environment:

  python -I backend/scripts/fever_subset.py \
      --claims data/external/fever/shared_task_dev.jsonl \
      --wiki-zip data/external/fever/wiki-pages.zip \
      --distractors 20000 --out data/external/fever/dev_closed_corpus.jsonl

A closed corpus makes retrieval much easier than open-corpus FEVER (5.4M pages). Always report
the setting next to the numbers.
"""

from __future__ import annotations

import argparse
import json
import random
import zipfile
from pathlib import Path


def gold_pages(claims: Path) -> set[str]:
    pages: set[str] = set()
    with claims.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            for group in json.loads(line).get("evidence") or []:
                for e in group:
                    if len(e) >= 4 and e[2] is not None:
                        pages.add(e[2])
    return pages


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claims", type=Path, required=True)
    ap.add_argument("--wiki-zip", type=Path, required=True)
    ap.add_argument("--distractors", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    gold = gold_pages(args.claims)
    rng = random.Random(args.seed)
    reservoir: list[str] = []
    seen = found = total = 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.wiki_zip) as zf, args.out.open("w", encoding="utf-8") as out:
        # Skip macOS resource-fork entries (__MACOSX/._*.jsonl) shipped inside the release zip.
        names = sorted(
            n for n in zf.namelist()
            if n.endswith(".jsonl") and not n.startswith("__MACOSX/") and not n.rsplit("/", 1)[-1].startswith("._")
        )
        for name in names:
            with zf.open(name) as fh:
                for raw in fh:
                    line = raw.decode("utf-8")
                    if not line.strip():
                        continue
                    total += 1
                    pid = json.loads(line).get("id", "")
                    if not pid:
                        continue
                    if pid in gold:
                        out.write(line if line.endswith("\n") else line + "\n")
                        found += 1
                    elif args.distractors:
                        seen += 1
                        if len(reservoir) < args.distractors:
                            reservoir.append(line)
                        else:
                            j = rng.randrange(seen)
                            if j < args.distractors:
                                reservoir[j] = line
        for line in reservoir:
            out.write(line if line.endswith("\n") else line + "\n")
    print(json.dumps({
        "wiki_pages_scanned": total,
        "gold_pages_needed": len(gold),
        "gold_pages_found": found,
        "distractor_pages": len(reservoir),
        "seed": args.seed,
        "out": str(args.out),
    }, indent=2))


if __name__ == "__main__":
    main()
