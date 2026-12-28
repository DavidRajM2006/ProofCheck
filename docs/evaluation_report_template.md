# ProofCheck evaluation report — TEMPLATE

> Fill this in only with numbers produced by actually running the scripts. Note any value that was not measured as "not measured".

## 1. System under test

- Git commit:
- Date run:
- LLM provider / model (extraction, explanation): `local-rules` | `anthropic:<model>`
- Retrieval: BM25 (k1=1.5, b=0.75), candidates per claim =
- Stance thresholds: relevance_min=, support_min=, entity_min=, predicate_min=
- Search provider: none | mock | <name>

## 2. Data

| Dataset | Split | # claims | Label distribution | Licence / provenance | Synthetic? |
|---|---|---|---|---|---|
| FEVER | | | | | |

Corpus setting: open (full wiki) / closed (gold pages + N distractors, seed=) — **state which**. Closed-corpus retrieval is easier than open-corpus.

Was any rule or threshold tuned on this split? yes / no. If yes, the numbers are not held-out.

## 3. Evidence retrieval (claims with gold evidence)

| Metric | Value |
|---|---|
| sentence Recall@1 | |
| sentence Recall@5 | |
| full-evidence-set Recall@5 | |
| MRR | |

## 4. Stance classification

ProofCheck MIXED and INSUFFICIENT → NOT ENOUGH INFO.

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| SUPPORTS | | | | |
| REFUTES | | | | |
| NOT ENOUGH INFO | | | | |
| **Macro-F1** | | | | |

Confusion matrix:

## 5. Abstention

| Metric | Value |
|---|---|
| Correct abstention rate on NEI | |
| Over-abstention rate on verifiable claims | |
| Wrong non-abstentions (SUPPORTS↔REFUTES errors) | |

## 6. Claim extraction (human-rated sample)

Sample size: ___ documents, ___ extracted claims, raters: ___

| Criterion | Definition | Result |
|---|---|---|
| Atomicity | claim states one checkable fact | % |
| Faithfulness | claim adds nothing that is absent from the source span | % |
| Coverage | checkable facts in text that were extracted | % |
| Offset accuracy | `doc[start:end]` matches the source span | % |

## 7. Citation correctness (manual)

Sample size: ___ displayed SUPPORTS/REFUTES assessments.

| Criterion | Result |
|---|---|
| Cited passage actually entails (SUPPORTS) / contradicts (REFUTES) the claim | % |
| Quote is verbatim and correctly attributed (automatically guaranteed; spot-check) | % |
| Explanation contains no claim absent from the passages | % |

## 8. Error analysis

List 5–10 representative failures, each with the claim, the gold label, the prediction, the passage and the cause (e.g. coreference, paraphrase, different attribute, missing page-title context, antonym list gap).

## 9. Limitations of this evaluation

- FEVER claims are Wikipedia-derived and do not represent all real-world misinformation.
- LIAR has no evidence passages and its ratings are not stance labels; it was / was not used, and how:
- Other:
