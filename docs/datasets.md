# Datasets

ProofCheck imports two benchmark datasets with **different schemas** and keeps their labels exactly as released. Benchmark labels are stored in `benchmark_claims` for offline evaluation only. They are never used to judge claims that users submit.

Every imported record keeps `dataset_name`, `dataset_split`, `record_id`/`dataset_record_id`, `licence`, `source_file` and an `is_synthetic` flag. Licence strings default to a description that tells you to verify the terms of the release you downloaded; pass `--licence` to record the exact terms.

## FEVER

Source: the FEVER shared-task release (Thorne et al., 2018). Download it from the official FEVER site. ProofCheck does not download anything for you. It has about 185k claims labelled SUPPORTS / REFUTES / NOT ENOUGH INFO, with evidence sentences from a 2017 Wikipedia dump. The claims are Wikipedia-derived and are not representative of real-world misinformation.

Claims file (`train.jsonl`, `shared_task_dev.jsonl`, …):

```json
{"id": 75397, "verifiable": "VERIFIABLE", "label": "SUPPORTS",
 "claim": "...", "evidence": [[[92206, 104971, "Page_Title", 7]]]}
```

`evidence` is a list of alternative evidence sets, each a list of `[annotation_id, evidence_id, page, sentence_id]` entries. For NOT ENOUGH INFO, page and sentence are `null`.

Wiki pages (`wiki-pages/wiki-NNN.jsonl`):

```json
{"id": "Page_Title", "text": "...", "lines": "0\tFirst sentence .\tlink\n1\tSecond sentence ."}
```

The importer turns each page into one `sources` row and each sentence into one `evidence_passages` row whose `passage_index` is the FEVER sentence id, with exact offsets. PTB tokens (`-LRB-` etc.) are decoded. For real pages, the URL is the English Wikipedia title URL; the text is the 2017 FEVER snapshot, not the live page. Synthetic sample pages get no URL.

```bash
python -m scripts.import_data fever-wiki   wiki-pages/wiki-001.jsonl
python -m scripts.import_data fever-claims shared_task_dev.jsonl --split dev [--limit 1000]
```

Importing all 5.4M pages into the live corpus is possible but slow, and the in-memory BM25 index is not designed for that scale. For evaluation, build a closed-corpus subset straight from the release zip (standard library only, about 2 minutes), then point the benchmark at it:

```bash
# downloads (not committed; data/external/ is git-ignored)
curl -o data/external/fever/shared_task_dev.jsonl https://fever.ai/download/fever/shared_task_dev.jsonl
curl -o data/external/fever/wiki-pages.zip        https://fever.ai/download/fever/wiki-pages.zip   # 1.7 GB

python -I backend/scripts/fever_subset.py --claims data/external/fever/shared_task_dev.jsonl \
    --wiki-zip data/external/fever/wiki-pages.zip --distractors 20000 --seed 13 \
    --out data/external/fever/dev_closed_corpus.jsonl
```

Then run the benchmark from `backend/`. `--jobs` only changes the speed, and values above 1 need Linux, macOS or the Docker image:

```bash
python -m scripts.benchmark_fever --wiki ../data/external/fever/dev_closed_corpus.jsonl \
    --claims ../data/external/fever/shared_task_dev.jsonl --jobs 4 --json ../data/external/fever/results.json
```

To retrain the stance model, download `https://fever.ai/download/fever/train.jsonl` (33 MB), build its corpus with `fever_subset.py` in the same way (`--out data/external/fever/train_closed_corpus.jsonl`), and run `scripts/train_stance.py`. Never train or tune on dev.

The zip contains macOS `__MACOSX/._*` entries that are not JSON; the subset script skips them. Report the closed-corpus setting next to any numbers.

## LIAR

Source: Wang (2017), "Liar, Liar Pants on Fire". About 12.8k short political statements rated by PolitiFact. `train.tsv` / `valid.tsv` / `test.tsv` are tab-separated, have **no header** and contain 14 columns:

| # | column | # | column |
|---|---|---|---|
| 0 | id (`2635.json`) | 7 | party |
| 1 | label | 8–12 | speaker credit-history counts (barely-true, false, half-true, mostly-true, pants-on-fire) |
| 2 | statement | 13 | context (venue) |
| 3 | subject(s) | | |
| 4 | speaker | | |
| 5 | speaker job title | | |
| 6 | state | | |

The six labels (`pants-fire, false, barely-true, half-true, mostly-true, true`) are editorial ratings. They are not passage-level SUPPORTS/REFUTES judgements, and they are stored unchanged. LIAR contains **no evidence passages**, so it is not imported into the evidence corpus and cannot measure retrieval. `REFERENCE_COARSE_MAPPING` in `app/ingest/liar.py` documents one possible coarse grouping for offline experiments only; nothing in the live pipeline uses it. A CSV with the same 14 columns (optional header) is also accepted. LIAR-PLUS (extra justification column) is rejected with a clear error.

```bash
python -m scripts.import_data liar liar_dataset/valid.tsv --split valid
```

## Bundled synthetic data (no download)

| File | What it is |
|---|---|
| `data/corpus/demo_corpus.jsonl` | 13 synthetic evidence documents written for the demo (CC0), including a fictional conflicting pair (Lake Verdan) |
| `data/demo/demo_article.txt` | demo input text |
| `data/demo/sample_report.txt` | fictional company report, to try "Add a document" |
| `data/demo/mock_search_results.json` | fixtures for `SEARCH_PROVIDER=mock` |
| `data/samples/fever/*.jsonl` | 6 fictional pages and 18 claims in FEVER format |
| `data/samples/liar/liar-sample.tsv` | 6 fictional statements in LIAR format |

The synthetic documents are not real publications and have no public URL. The UI says so and offers the stored text instead.

## Curated live-demo snapshot (optional)

To demo current public claims, create a JSONL file in the corpus format (`title, text, url, publisher, domain, published_date, licence, provenance_note, is_synthetic: false`). Use text you have the right to store, record the retrieval date in `provenance_note`, keep the file under version control as a dated snapshot, and import it with `import_data corpus`.
