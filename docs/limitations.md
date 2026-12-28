# Known limitations and risks

## What ProofCheck is not

- It is not a definitive fact-check and does not detect all misinformation.
- It does not judge whole articles. A text can mix accurate, inaccurate and unverifiable claims.
- "Insufficient evidence" means *unverified with the sources available here*, not false. ProofCheck words results as evidence assessments and never says that a person or organisation lied.
- No live web search ships with the MVP. `SEARCH_PROVIDER=mock` returns fixtures, which are labelled MOCK in the API and the UI.

## Method limitations (local pipeline)

- **Lexical matching.** BM25 and term-overlap rules miss paraphrases and synonyms ("finished" vs "completed"), and they don't understand implication, sarcasm, hedging, time ("currently", "last year") or missing context.
- **Contradiction detection is narrow.** It covers negation of the claim's own statement, figures that describe the same thing, a fixed antonym list and a different name in the same role. On FEVER dev it finds only about 25% of false claims. Claims that are false in other ways (e.g. "main industry is tourism" vs "shipbuilding") usually come out INSUFFICIENT, not REFUTES. This is deliberate: when no rule fires, the system abstains rather than guesses.
- **Coreference.** Names may come from the surrounding passage and from the source title (so "Kerrow was born in Marsk" on the *Ana Kerrow* page matches "Ana Kerrow"). Pronouns are not otherwise resolved, and what is said about the subject must appear in the quoted sentence.
- **Word order.** Who did what is checked only for simple sentences with capitalised names ("Google acquired YouTube", "YouTube was acquired by Google"). If the roles are swapped or unclear, the system abstains. Swapped lowercase nouns ("the dog chased the cat") are not detected.
- **Numbers.** Two figures are compared only when small patterns suggest that they describe the same thing (same unit or counted noun, or a date of the same event). Rounded values agree ("8,849 m" and "8,848.86 m"). Units are not converted, ranges and decades are not reconciled, and number words ("two") are not normalised.
- **Names.** A different name in the same role is treated as a contradiction even if both can be true ("born in England" vs "born in London").
- **Claim extraction (local rules).** It uses sentence splitting with simple compound splitting and pronoun substitution. It can over-split, under-split, or keep claims that need context. Users should review the claims, which is why the UI asks them to.
- **Source independence** is counted by domain + title. Syndicated copies on different domains would be counted twice.
- **Source credibility is not scored.** A reputable source may not address the claim, and a cited source can be wrong, stale or manipulated. The UI shows the date when known and warns when it is unknown.
- **Learned model.** Its weights and cut-offs come from FEVER train, which is Wikipedia text, where page titles help a lot. On other documents it adds fewer verdicts, and the fixed rules do most of the work. Its score is not calibrated, which is why no probability is shown.

## Documents added by users

- "Supported" means that the document says so. ProofCheck does not check whether the document is true, current or genuine.
- Only UTF-8 `.txt`, `.md` and `.html` files are accepted, up to 50,000 characters each. PDF is not supported yet.
- Each statement is compared with one sentence at a time. Facts spread over several sentences or tables are missed, and so are many paraphrases. For example, a wrong founder's name was not flagged in our demo test when the sentence said only "the company".
- A document is used only by its own analysis, but there is no login: anyone who has the analysis ID can read it. Do not upload confidential files to a shared server.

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

- On FEVER dev (19,998 claims, closed corpus), stance macro-F1 is 0.487. SUPPORTS precision is 0.77 and REFUTES precision is 0.66, but REFUTES recall is only 0.25, and the system abstains on 61% of verifiable claims. See `docs/evaluation_report.md` for numbers and error analysis.
- The dev set was already used once for error analysis, and those errors guided the rule fixes, so it is no longer fully unseen.
- About one in three REFUTES results is wrong. Every REFUTES result therefore carries a warning in its limitations.
- The closed-corpus setting makes retrieval easier than real use. Open-corpus and real-world performance will be lower.
- FEVER claims are Wikipedia-derived and do not represent real-world misinformation.
- Claim-extraction quality and citation correctness have not been rated by people yet; see `docs/evaluation_report_template.md`.
