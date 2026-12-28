# ProofCheck evaluation report: FEVER dev (local pipeline)

All numbers below were produced by running `scripts/benchmark_fever.py`. The raw output is in [benchmark_results/fever_dev_closed.md](benchmark_results/fever_dev_closed.md) and [benchmark_results/fever_dev_closed_summary.json](benchmark_results/fever_dev_closed_summary.json).

## 1. System under test

- Rules at commit `daecd16`. They were frozen and committed **before** this run, and nothing was changed after seeing the results, so these are held-out numbers.
- Claim extraction: not evaluated here. FEVER claims are already atomic and are used as given.
- Retrieval: BM25 (k1=1.5, b=0.75), 20 candidate sentences per claim.
- Stance: local rules, with thresholds relevance_min=0.45, support_min=0.8, entity_min=0.5, predicate_min=0.5.
- No LLM, no external search. Runtime: 545 s on a laptop, single process.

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
| SUPPORTS | 0.763 | 0.313 | 0.444 | 6,666 |
| REFUTES | 0.494 | 0.294 | 0.369 | 6,666 |
| NOT ENOUGH INFO | 0.386 | 0.770 | 0.514 | 6,666 |
| **Macro-F1** | | | **0.442** | |

Accuracy is 0.459. For reference, always predicting one class gives 0.333 on this balanced split.

Confusion matrix (rows = gold, columns = predicted):

| gold \ pred | SUPPORTS | REFUTES | NEI |
|---|---|---|---|
| SUPPORTS | 2,084 | 825 | 3,757 |
| REFUTES | 297 | 1,961 | 4,408 |
| NEI | 350 | 1,183 | 5,133 |

## 5. Abstention

| Metric | Value |
|---|---|
| Correct abstention rate on NEI | 0.770 |
| Over-abstention rate on verifiable claims | 0.612 |
| Wrong direction (SUPPORTS↔REFUTES) | 1,122 of 13,332 verifiable claims (8.4%) |

## 6. What this means

- **A "supported" result is right about three times out of four (precision 0.76).** That is the most trustworthy output.
- **A "contradicted" result is right only about half the time (precision 0.49).** Many REFUTES predictions are wrong: 825 supported claims and 1,183 unverifiable claims were marked contradicted. The UI and docs must not present REFUTES as strong evidence, and the limitations now say so.
- **The system is conservative.** It abstains on 61% of verifiable claims, mostly because lexical rules miss paraphrases. This matches the design goal of preferring "insufficient evidence" over guessing, but it means low recall.
- This is a transparent, rule-based baseline. It is not competitive with trained FEVER systems, which reach macro-F1 well above this.

## 7. Error analysis (sampled from wrong REFUTES predictions)

| Claim (gold) | Likely cause |
|---|---|
| "In 1987, Michael B. Jordan was born." (SUPPORTS) | **Figure differs** fired on a sentence that holds other dates |
| "Little Dorrit was published in France in the 1850s." (SUPPORTS) | "1850s" vs specific years: numbers are compared as strings |
| "Pakistan's … economy is the 25th largest …" (SUPPORTS) | Ordinals and other figures in the same sentence |
| "Despicable Me 2 was directed by someone." (SUPPORTS) | **Different name** fired: the passage names the directors, and the claim has no name |
| "Morse code is less sensitive to poor signal conditions." (SUPPORTS) | **Antonym** pair more/less fired across a comparative |
| "Ashton Kutcher is a romantic comedy actor." (SUPPORTS) | Paraphrase: the evidence never says "romantic comedy actor" literally |
| "The Baja 1000 had Mickey Thompson as a participant in 1976." (NEI) | Year mismatch with a related sentence about another year |
| "Ekta Kapoor produced an American soap opera." (NEI) | "Different name" (Indian vs American), on a related but non-evidential sentence |

Main causes, in order of how often they appeared in the sample: (1) number comparison does not align a figure with what it measures; (2) the single-name substitution heuristic; (3) paraphrase and synonym gaps; (4) antonyms in comparatives.

## 8. Not measured yet

- Claim-extraction quality on real articles (needs human rating; see the template).
- Citation correctness rated by people. Citation integrity (verbatim quotes from stored passages) is enforced and tested automatically, but whether a cited passage really entails or contradicts the claim needs human judgement. Section 6 suggests REFUTES citations need the most scrutiny.
- LIAR: it ships no evidence passages, so it cannot be scored with this pipeline.
- The optional Claude provider (no API key was available).

## 9. Suggested next steps

Tune on FEVER **train**, never on dev, then re-run dev:
- align figures with their unit or measured attribute before flagging a mismatch;
- drop the name-substitution signal, or require the substituted name to fill the same role;
- add a trained NLI model behind the existing `judge_passage` interface for stance, keeping the abstention policy;
- add a dense retriever alongside BM25.
