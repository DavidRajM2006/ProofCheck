# Architecture

```
text / file / URL
      │  sanitise (HTML → text), size limits, SSRF-safe fetch
      ▼
submitted_documents ──► claim extraction (LLMProvider: local rules | Anthropic)
                          │ validated against ClaimExtractionResult; spans mapped to doc offsets
                          ▼
                       claims  ◄── user edits / deletes / adds (audited)
                          │
                          ▼  for each claim
          ┌───────────── retrieval (separate component) ─────────────┐
          │ LocalBM25Retriever over evidence_passages                 │
          │ + optional SearchProvider (mock): results STORED first    │
          └──────────────────────────────────────────────────────────┘
                          ▼
            rerank + per-passage stance (rules + small model, inspectable signals)
                          ▼
            aggregate + abstention policy → stance, coverage, limitations
                          ▼
            explanation (LLMProvider) → citation validation → fallback to template
                          ▼
            claim_assessments + assessment_evidence (verbatim quotes, offsets)
                          ▼
                    claim-by-claim report
```

## Separation of concerns

| Component | Decides | Never does |
|---|---|---|
| `LLMProvider` (`app/providers/llm`) | claim wording; explanation prose | stance, retrieval, quotes, URLs, dates, sources |
| Retrieval (`app/pipeline/retrieval.py`) | which stored passages are candidates | generate text |
| `SearchProvider` (`app/providers/search`) | external candidate documents | get cited without being stored first |
| Stance (`app/pipeline/stance.py`) | per-passage stance, claim stance, coverage | output probabilities |
| Citations (`app/pipeline/citations.py`) | whether a citation may be shown | — |

To swap vendors, implement `LLMProvider.extract_claims` / `LLMProvider.explain`, or `SearchProvider.search`, and register the new class in the factory (`get_llm_provider` / `get_search_provider`). Nothing else changes.

## Provenance and citation integrity

- `sources.text` stores the full text as retrieved. `evidence_passages` are exact slices of it: `sources.text[char_start:char_end] == passage.text`.
- `assessment_evidence.quote` is an exact slice of the passage: `passage.text[quote_start:quote_end] == quote`.
- `validate_citation` checks both conditions before an assessment is stored. A failure raises an error and is never shown to the user.
- An LLM explanation may only reference passage IDs from the retrieved set. Otherwise it is discarded, and the local template is used instead.
- Source metadata (title, publisher, domain, date, URL, licence, dataset/split) is rendered from the database only.
- `claims.doc_start/doc_end` point into `submitted_documents.text`. If a model returns a span that cannot be found in the text, the offsets are left empty and the user is told.

## Stance (local, transparent)

For each candidate passage, ProofCheck picks the best-matching sentence as the quote. Names may come from anywhere in the passage, while what is said about them must appear in the quoted sentence. Then:

1. **Signals** (`app/pipeline/signals.py`): the claim's own statement is negated on one side only ("not", "failed to"…); a figure differs and both figures describe the same thing; an antonym is said about the same thing (largest/smallest, before/after…); another name, or another nationality, stands in the same role.
2. **Word-order check:** if the passage swaps who did what, or leaves it unclear, the passage is neutral.
3. **Clear cases are decided by fixed rules** (`features.compare`). *Contradicts:* at least 45% of the claim's non-numeric terms, half of its names and half of what is said are present, and there is a direct signal. *Supports:* no signal, at least 80% of all terms, every name, every figure (rounded values count) and any before/after/above/below/more/less word present.
4. **The learned model decides the rest** (`features.verdict`, weights in `stance_weights.json`). Two logistic regressions, trained on FEVER train only, add up weighted signals. The model can only add verdicts to those of the fixed rules. It can never contradict a claim without a named signal, and it can never support one that the rules block.
5. Anything else is "related, not conclusive" (neutral).

Every decision records its signals, which are stored in `claim_assessments.signals` and shown to the user as reasons.

## Abstention policy

| Situation | Stance | Coverage |
|---|---|---|
| No passage passes the relevance gate | INSUFFICIENT | none |
| Relevant passages, none conclusive | INSUFFICIENT | weak |
| Conclusive passages both support and contradict | MIXED (abstention) | limited / moderate |
| Only supporting or only contradicting | SUPPORTS / REFUTES | limited (1 source), moderate (2), strong (3+) |

Independent sources are counted by domain + title, so two passages from the same document count once. Coverage describes how much evidence there is. It is not a probability, and it does not measure source credibility.

## Documents added by users

`POST /api/analyses/{id}/documents` stores an uploaded file as a source with `sources.analysis_id` set. If an analysis has such documents, its claims are checked only against them, and nothing is sent to a search provider. Shared-corpus searches always exclude them. Adding or removing a document clears the earlier assessments of that analysis, because the evidence changed; the audit log keeps the event.

## Data model

`analyses` 1–1 `submitted_documents`; `analyses` 1–n `claims` 1–n `claim_assessments` 1–n `assessment_evidence` n–1 `evidence_passages` n–1 `sources`. `user_feedback` references an analysis and, optionally, a claim and an assessment. `audit_events` logs creation, edits, deletions, checks, feedback, imports and rejected URLs, keyed by a hashed client identifier (raw IPs are never stored). `benchmark_claims` holds FEVER/LIAR records with their original labels.

Assessments are append-only, except when a document is added or removed (see above). Editing a claim makes its previous assessment stale, so it isn't shown until the claim is checked again.

## Retrieval and pgvector

Retrieval is a pure-Python BM25 index over all stored passages. It is cached per process and rebuilt when the passage count changes. pgvector is not used: the MVP ships no embedding model, and adding vectors without one would not help. A dense retriever can be added later as another retriever class whose candidates are merged with BM25 in `check_claim`. The Postgres image can be switched to `pgvector/pgvector` at that point.

## Security controls

- Input limits: text, upload size, claim count and length, feedback length, total request body size.
- Rate limiting: in-process sliding window per hashed client (general and heavy buckets). Use a shared store if you run multiple workers.
- Uploads: `.txt`, `.md` and `.html` only, UTF-8, with a binary check. HTML is converted to text and never rendered.
- URL fetch (off by default): http/https on ports 80/443 only, no credentials in URLs, DNS-resolved addresses must be globally routable, redirects followed manually and re-validated (max 3), timeouts, a byte cap and a content-type allowlist.
- Frontend: React escaping; links rendered only for http(s) URLs with `rel="noopener noreferrer nofollow"`; restrictive CSP meta tag.
- API: security headers, strict CORS origin list, Pydantic `extra="forbid"` on request bodies.
