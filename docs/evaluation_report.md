# ProofCheck evaluation report: FEVER dev (local pipeline)

All numbers below were produced by running `scripts/benchmark_fever.py`. The raw output is in [benchmark_results/fever_dev_closed.md](benchmark_results/fever_dev_closed.md) and [benchmark_results/fever_dev_closed_summary.json](benchmark_results/fever_dev_closed_summary.json). Earlier runs are kept in [fever_dev_closed_before_fixes.md](benchmark_results/fever_dev_closed_before_fixes.md) and [fever_dev_closed_rules_only_summary.json](benchmark_results/fever_dev_closed_rules_only_summary.json).

## 1. System under test

- Rules and model at commit `1453dce`, committed before this run and not changed after seeing the results.
- **The dev set is no longer fully unseen.** It was used once for error analysis (section 7), and those errors guided the rule fixes. The model and its cut-offs were learned from FEVER **train** only. Three versions have now been scored on dev; only the first run (`f26634a`) was fully held-out.
- Claim extraction: not evaluated here. FEVER claims are already atomic and are used as given.
- Retrieval: BM25 (k1=1.5, b=0.75), 20 candidate sentences per claim. Unchanged since the first run.
- Stance: fixed rules for clear cases, plus a small learned model for the rest (cut-offs 0.5 for "supported" and 0.24 for "contradicted"). See [architecture.md](architecture.md).
- No LLM, no external search. Runtime: 79 s with 6 processes (`--jobs 6`).

An earlier version of this report cited commit `daecd16`. That commit exists only in the author's local history: a rebase before publication gave it the new ID `f26634a`, with identical files.

### Three versions compared

The first version was re-run and gave the same 19,998 predictions as the published run.

| Metric | First version (`f26634a`) | Rule fixes only (`a607b81`) | Rules + model (`1453dce`) | Now vs first |
|---|---|---|---|---|
| Macro-F1 | 0.442 | 0.429 | **0.487** | better |
| Accuracy | 0.459 | 0.472 | **0.506** | better |
| SUPPORTS precision | 0.763 | 0.779 | 0.770 | better |
| SUPPORTS recall | 0.313 | 0.367 | 0.425 | better |
| SUPPORTS F1 | 0.444 | 0.499 | 0.548 | better |
| REFUTES precision | 0.494 | 0.681 | 0.663 | better |
| REFUTES recall | 0.294 | 0.148 | 0.253 | **worse** |
| REFUTES F1 | 0.369 | 0.243 | 0.367 | about the same |
| NOT ENOUGH INFO F1 | 0.514 | 0.544 | 0.548 | better |
| Wrong direction (SUPPORTS↔REFUTES) | 1,122 | 491 | 636 | better |
| REFUTED claims marked SUPPORTS | 297 | 312 | 377 | **worse** |
| NOT ENOUGH INFO claims marked SUPPORTS | 350 | 380 | 469 | **worse** |
| Correct abstention on NOT ENOUGH INFO | 0.770 | 0.901 | 0.840 | better |
| Abstention on verifiable claims | 0.612 | 0.706 | 0.613 | about the same |
| Abstention on all claims | 0.665 | 0.771 | 0.689 | slightly more |
| Retrieval (all metrics) | | | | unchanged |

### How the model was trained

- Data: 12,000 balanced FEVER train claims to learn from and 6,000 to check on, with no evidence page in both. Claims that also appear in dev were skipped. The corpus was the gold pages of all train claims plus 20,000 random pages (seed 13).
- Two logistic regressions weigh signals that compare the claim with a passage. The weights are in `backend/app/pipeline/stance_weights.json`. A contradiction still needs a named reason.
- Features of the claim alone were left out on purpose. In FEVER, words such as "not" and "only" predict REFUTES without any evidence, which would raise the score without checking anything.
- The cut-offs were chosen on the "learn" claims: the best macro-F1 with "supported" precision of at least 0.78 and "contradicted" precision of at least 0.70.
- On the 6,000 "check" claims, macro-F1 was 0.511. The first version scored 0.449 on the same claims.
- To repeat it: `scripts/train_stance.py`.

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
| SUPPORTS | 0.770 | 0.425 | 0.548 | 6,666 |
| REFUTES | 0.663 | 0.253 | 0.367 | 6,666 |
| NOT ENOUGH INFO | 0.406 | 0.840 | 0.548 | 6,666 |
| **Macro-F1** | | | **0.487** | |

Accuracy is 0.506. For reference, always predicting one class gives 0.333 on this balanced split.

Confusion matrix (rows = gold, columns = predicted):

| gold \ pred | SUPPORTS | REFUTES | NEI |
|---|---|---|---|
| SUPPORTS | 2,832 | 259 | 3,575 |
| REFUTES | 377 | 1,689 | 4,600 |
| NEI | 469 | 600 | 5,597 |

## 5. Abstention

| Metric | Value |
|---|---|
| Correct abstention rate on NEI | 0.840 |
| Over-abstention rate on verifiable claims | 0.613 |
| Abstention rate on all claims | 0.689 |
| Wrong direction (SUPPORTS↔REFUTES) | 636 of 13,332 verifiable claims (4.8%) |

## 6. What this means

- **A "supported" result is right about 77% of the time**, and the system now finds 42% of the true claims (31% in the first version).
- **A "contradicted" result is right about 66% of the time**, up from 49%. About one in three is still wrong, so the UI keeps its warning.
- **It still misses most false claims.** It finds 25% of them, fewer than the first version (29%). The first version found more by also accusing many correct claims: its wrong REFUTES results numbered 2,008, against 859 now.
- **The system is conservative.** It gives no verdict on 61% of verifiable claims, because word-based signals miss many paraphrases.
- This is a transparent baseline. It is not competitive with trained FEVER systems, which reach macro-F1 well above this.

## 7. Error analysis of the first run (wrong REFUTES predictions)

The causes below were checked by re-running each claim with the first run's rules and reading the signal that fired. An earlier version of this table guessed some causes wrongly. In particular, it blamed the Morse code error on the more/less antonym rule. That rule could not fire: "more" was removed as a stopword before the comparison. The real cause was the negation rule.

| Claim (gold) | Signal that fired | After the rule fixes |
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

- Accuracy on documents that users add. The model learned from Wikipedia, so these numbers may not carry over.
- Claim-extraction quality on real articles (needs human rating; see the template).
- Citation correctness rated by people. Citation integrity (verbatim quotes from stored passages) is enforced and tested automatically, but whether a cited passage really entails or contradicts the claim needs human judgement. Section 6 suggests REFUTES citations need the most scrutiny.
- LIAR: it ships no evidence passages, so it cannot be scored with this pipeline.
- The optional Claude provider (no API key was available).

## 9. Suggested next steps

Tune on FEVER **train**, never on dev, and report on a split that has not been used for error analysis:
- find more false claims (REFUTES recall is 0.25), for example with better handling of "only" and of dates;
- add a pretrained NLI model behind the existing `judge_passage` interface for stance, keeping the abstention policy;
- add a dense retriever alongside BM25.
