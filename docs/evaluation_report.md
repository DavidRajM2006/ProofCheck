# ProofCheck evaluation report: FEVER dev (local pipeline)

All numbers below were produced by running `scripts/benchmark_fever.py`. The raw output is in [benchmark_results/fever_dev_closed.md](benchmark_results/fever_dev_closed.md) and [benchmark_results/fever_dev_closed_summary.json](benchmark_results/fever_dev_closed_summary.json). The first run is kept in [benchmark_results/fever_dev_closed_before_fixes.md](benchmark_results/fever_dev_closed_before_fixes.md).

## 1. System under test

- Rules at commit `a607b81`, committed before this run and not changed after seeing the results.
- **The dev set is no longer fully unseen.** It was already used once for error analysis (section 7), and those errors guided the fixes measured here. No threshold was tuned on it, but these are not clean held-out numbers. The first run (rules at `f26634a`) was held-out.
- Claim extraction: not evaluated here. FEVER claims are already atomic and are used as given.
- Retrieval: BM25 (k1=1.5, b=0.75), 20 candidate sentences per claim. Unchanged since the first run.
- Stance: local rules, with thresholds relevance_min=0.45, support_min=0.8, entity_min=0.5, predicate_min=0.5 (unchanged).
- No LLM, no external search. Runtime: 78 s with 4 processes (`--jobs 4`).

An earlier version of this report cited commit `daecd16`. That commit exists only in the author's local history: a rebase before publication gave it the new ID `f26634a`, with identical files.

### Before and after the fixes

"Before" was re-run and gave the same 19,998 predictions as the published run.

| Metric | Before (`f26634a`) | After (`a607b81`) | |
|---|---|---|---|
| REFUTES precision | 0.494 | **0.681** | better |
| REFUTES recall | 0.294 | 0.148 | **worse** |
| REFUTES F1 | 0.369 | 0.243 | **worse** |
| SUPPORTS precision | 0.763 | 0.779 | better |
| SUPPORTS recall | 0.313 | 0.367 | better |
| SUPPORTS F1 | 0.444 | 0.499 | better |
| NOT ENOUGH INFO F1 | 0.514 | 0.544 | better |
| Accuracy | 0.459 | 0.472 | better |
| Macro-F1 | 0.442 | 0.429 | **worse** |
| Wrong direction (SUPPORTS↔REFUTES) | 1,122 | 491 | better |
| REFUTED claims marked SUPPORTS | 297 | 312 | **worse** |
| NOT ENOUGH INFO claims marked SUPPORTS | 350 | 380 | **worse** |
| Correct abstention on NOT ENOUGH INFO | 0.770 | 0.901 | better |
| Abstention on verifiable claims | 0.612 | 0.706 | **worse** |
| Abstention on all claims | 0.665 | 0.771 | more abstention |
| Retrieval (all metrics) | | | unchanged |

## 2. Data

| Dataset | Split | Claims | Labels | Licence / provenance |
|---|---|---|---|---|
| FEVER (official release, fever.ai) | shared_task_dev | 19,998 | 6,666 each of SUPPORTS / REFUTES / NOT ENOUGH INFO | Wikipedia page terms, else CC BY-SA 3.0 (per the release's `license.html`) |

**Corpus setting: closed.** The index holds 2,860 of the 2,892 gold-evidence pages plus 20,000 randomly sampled distractor pages (seed 13): 22,787 pages and 119,692 sentences in total. Thirty-two gold pages could not be matched by title. The subset was built with `scripts/fever_subset.py`.

Retrieval in this setting is **much easier** than open-corpus FEVER over 5.4M pages, so these retrieval numbers are an upper bound for this retriever.

## 3. Evidence retrieval (13,332 verifiable claims)

| Metric | Value |
|---|---|
| Sentence Recall@1 | 0.510 |
| Sentence Recall@5 | 0.730 |
| Sentence Recall@10 | 0.789 |
| Full-evidence-set Recall@5 | 0.675 |
| Full-evidence-set Recall@10 | 0.734 |
| MRR | 0.606 |

## 4. Stance classification (19,998 claims)

ProofCheck's MIXED and INSUFFICIENT both count as NOT ENOUGH INFO.

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| SUPPORTS | 0.779 | 0.367 | 0.499 | 6,666 |
| REFUTES | 0.681 | 0.148 | 0.243 | 6,666 |
| NOT ENOUGH INFO | 0.390 | 0.901 | 0.544 | 6,666 |
| **Macro-F1** | | | **0.429** | |

Accuracy is 0.472. For reference, always predicting one class gives 0.333 on this balanced split.

Confusion matrix (rows = gold, columns = predicted):

| gold \ pred | SUPPORTS | REFUTES | NEI |
|---|---|---|---|
| SUPPORTS | 2,446 | 179 | 4,041 |
| REFUTES | 312 | 985 | 5,369 |
| NEI | 380 | 282 | 6,004 |

## 5. Abstention

| Metric | Value |
|---|---|
| Correct abstention rate on NEI | 0.901 |
| Over-abstention rate on verifiable claims | 0.706 |
| Abstention rate on all claims | 0.771 |
| Wrong direction (SUPPORTS↔REFUTES) | 491 of 13,332 verifiable claims (3.7%) |

## 6. What this means

- **A "supported" result is right about 78% of the time (precision 0.78).**
- **A "contradicted" result is right about 68% of the time (precision 0.68), up from 49%.** About one in three is still wrong, so the UI keeps its warning.
- **The price is recall.** The system now finds only 15% of the false claims, down from 29%. Of the REFUTES predictions that were dropped, 1,005 had been labelled correctly in the first run. This is why macro-F1 fell from 0.442 to 0.429.
- **The system abstains more.** It gives no verdict on 71% of verifiable claims. This follows the design goal of preferring "insufficient evidence" over guessing.
- This is a transparent, rule-based baseline. It is not competitive with trained FEVER systems, which reach macro-F1 well above this.

## 7. Error analysis of the first run (wrong REFUTES predictions)

The causes below were checked by re-running each claim with the first run's rules and reading the signal that fired. An earlier version of this table guessed some causes wrongly. In particular, it blamed the Morse code error on the more/less antonym rule. That rule could not fire: "more" was removed as a stopword before the comparison. The real cause was the negation rule.

| Claim (gold) | Signal that fired | Now |
|---|---|---|
| "In 1987, Michael B. Jordan was born." (SUPPORTS) | **Figure**: birth years of other people named Michael or Jordan | INSUFFICIENT |
| "Little Dorrit was published in France in the 1850s." (SUPPORTS) | **Figure**: "1850s" vs 1855 and 1857; **name**: France vs Charles (Dickens) | INSUFFICIENT |
| "Pakistan's semi-industrialized economy is the 25th largest in the world in purchasing power parity." (SUPPORTS) | **Figure**: another source says 24th | REFUTES (sources differ) |
| "Despicable Me 2 was directed by someone." (SUPPORTS) | **Figure**: the "2" in the title vs "10th Seiyu Awards" | INSUFFICIENT |
| "Morse code is less sensitive to poor signal conditions." (SUPPORTS) | **Negation**: "without a decoding device" later in the sentence | SUPPORTS |
| "Ashton Kutcher is a romantic comedy actor." (SUPPORTS) | **Negation**: the "No" in the film title "No Strings Attached" | INSUFFICIENT |
| "The Baja 1000 had Mickey Thompson as a participant in 1976." (NEI) | **Figure**: the "1000" in the race name and years of other events | INSUFFICIENT |
| "Ekta Kapoor produced an American soap opera." (NEI) | **Name**: American vs Balaji (a production company) | INSUFFICIENT |

These examples are a small sample, not a count of how often each cause occurs. The errors that remain after the fixes have not been analysed, to avoid using the dev set further.

## 8. Not measured yet

- Claim-extraction quality on real articles (needs human rating; see the template).
- Citation correctness rated by people. Citation integrity (verbatim quotes from stored passages) is enforced and tested automatically, but whether a cited passage really entails or contradicts the claim needs human judgement. Section 6 suggests REFUTES citations need the most scrutiny.
- LIAR: it ships no evidence passages, so it cannot be scored with this pipeline.
- The optional Claude provider (no API key was available).

## 9. Suggested next steps

Tune on FEVER **train**, never on dev, and report on a split that has not been used for error analysis:
- recover some of the lost REFUTES recall, starting from an error analysis on train;
- add a trained NLI model behind the existing `judge_passage` interface for stance, keeping the abstention policy;
- add a dense retriever alongside BM25.
