# Known limitations and risks

## What ProofCheck is not

- It is not a definitive fact-check and does not detect all misinformation.
- It does not judge whole articles. A text can mix accurate, inaccurate and unverifiable claims.
- "Insufficient evidence" means *unverified with the sources available here*, not false. ProofCheck words results as evidence assessments and never says that a person or organisation lied.
- No live web search ships with the MVP. `SEARCH_PROVIDER=mock` returns fixtures, which are labelled MOCK in the API and the UI.

## Method limitations (local pipeline)

- **Lexical matching.** BM25 and term-overlap rules miss paraphrases and synonyms ("finished" vs "completed"), and they don't understand implication, sarcasm, hedging, time ("currently", "last year") or missing context.
- **Contradiction detection is narrow.** It covers negation, figures, a fixed antonym list and single-name substitution. Claims that are false in other ways (e.g. "main industry is tourism" vs "shipbuilding") usually come out INSUFFICIENT, not REFUTES. This is deliberate: when no rule fires, the system abstains rather than guesses.
- **Coreference.** Names are taken from the surrounding passage, but FEVER-style single-sentence passages that rely on the *page title* for their subject ("Kerrow was born in Marsk" on the Ana Kerrow page) are not matched to "Ana Kerrow". This causes most of the over-abstention on the synthetic FEVER sample.
- **Numbers.** Numbers are compared as strings (after comma removal). "8,849 m" vs "8,848.86 m", unit conversions and ranges are not reconciled, and number words ("two") are not normalised.
- **Claim extraction (local rules).** It uses sentence splitting with simple compound splitting and pronoun substitution. It can over-split, under-split, or keep claims that need context. Users should review the claims, which is why the UI asks them to.
- **Source independence** is counted by domain + title. Syndicated copies on different domains would be counted twice.
- **Source credibility is not scored.** A reputable source may not address the claim, and a cited source can be wrong, stale or manipulated. The UI shows the date when known and warns when it is unknown.
- **Thresholds** were set by hand and checked against the synthetic sample and demo. They are not calibrated, which is why no probability is shown.

## LLM provider (optional)

- The language model only rewords claims and explanations, and its output is schema-validated. It can still extract a claim that subtly changes the meaning of the text. The span check catches spans that can't be found in the text, but not claim text that differs from its span.
- Explanations are constrained to stored passages. Their wording is not automatically checked for faithfulness beyond the citation-ID and no-URL checks.

## Engineering limitations

- Rate limiting is in-process. Multiple workers need a shared store.
- URL fetching validates resolved IPs before connecting. A DNS answer that changes between the check and the connection (DNS rebinding) is not fully prevented. Keep `URL_FETCH_ENABLED=false` in untrusted deployments, or add an egress proxy that enforces the same policy.
- There is no authentication: anyone who can reach the API can read an analysis whose ID they know. Analysis IDs are random UUIDs, but they are not secrets.
- The BM25 index lives in memory and is rebuilt when the passage count changes. That is fine for thousands of passages, but not for the full FEVER wiki.
- Uploads accept only UTF-8 `.txt`, `.md` and `.html`. PDF and DOCX are not supported.

## Evaluation status

- The only benchmark numbers produced so far come from the 18-claim synthetic FEVER-format sample (`docs/benchmark_results/fever_sample.md`). The rules were developed alongside it, so it is not held-out, and it says nothing about real-world accuracy.
- Claim-extraction quality and citation correctness have not been rated by humans yet; see `docs/evaluation_report_template.md`.
