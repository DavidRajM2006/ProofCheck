<div align="center">

# ProofCheck

**Claim-level fact verification with inspectable evidence, and the honesty to say "not enough evidence".**

[![CI](https://github.com/DavidRajM2006/ProofCheck/actions/workflows/ci.yml/badge.svg)](https://github.com/DavidRajM2006/ProofCheck/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)

</div>

---

A news article or a forwarded message usually mixes several claims: some accurate, some wrong, some unverifiable. Labelling the whole text "fake" or "real" hides that.

**ProofCheck** splits text into atomic factual claims and retrieves evidence for each one. For every claim it shows the **exact quoted passages and their sources**, and gives an assessment of *supported*, *contradicted*, *conflicting* or *insufficient evidence*. When the evidence is missing, weak or conflicting, it abstains instead of guessing. It shows no made-up confidence percentage.

<p align="center">
  <img src="docs/screenshots/04-conflicting-evidence.png" width="720" alt="A claim card showing two sources that disagree, each with the exact quoted passage, source, date and provenance">
  <br><em>Two sources disagree about a lake's depth. ProofCheck shows both passages and draws no conclusion.</em>
</p>

## Highlights

- **Claim by claim, never a whole-article verdict.** The report summarises claim-level results and states that it is not a verdict on the text.
- **Bring your own document.** Add a report or an article as evidence, and claims are checked only against it, with exact quotes. It is never used for anyone else's analysis.
- **Every assessment is grounded in stored evidence.** Each quote is checked to be a verbatim slice of a passage, and each passage a verbatim slice of a stored source. Citations that fail the check are never shown.
- **An explicit abstention policy.** Missing or weak evidence gives *insufficient evidence*, and disagreeing sources give *conflicting evidence*. Both say "unverified here", not "false".
- **The language model is optional and kept on a leash.** The model only extracts claims and words explanations. It never decides the stance, and it cannot invent sources, quotes, URLs or dates: outputs are validated with Pydantic, and anything citing an unretrieved passage is discarded. It runs fully offline with transparent local rules.
- **Swappable providers.** `LLMProvider` and `SearchProvider` interfaces let you change vendors without touching application logic. A mock search provider is included and clearly labelled MOCK.
- **Measured, not claimed.** The FEVER dev benchmark ran on all 19,998 claims, with an error analysis and a before/after comparison.
- **Security basics.** Rate limits, input limits, HTML and upload sanitising, SSRF-protected URL ingestion, and an audit trail.

## Example

Input (the bundled demo text, [`data/demo/demo_article.txt`](data/demo/demo_article.txt)):

> The Eiffel Tower in Paris was completed in 1889, and it is about 330 metres tall. Many visitors say it is the most beautiful monument in Europe. The Great Wall of China is visible to the naked eye from the Moon. Mount Everest is the highest mountain above sea level. Lake Verdan has a maximum depth of 112 metres. The Apollo 11 mission landed the first humans on the Moon in 1972. Mars has two small moons. The city of Brindlemoor opened a new public library in 2019. Should we trust everything we read online?

**Step 1: extract claims.** ProofCheck finds 8 checkable claims. It splits the compound first sentence and resolves "it" to "The Eiffel Tower in Paris". It skips the opinion ("most beautiful") and the question. Each claim records where it came from in the text, and the user can edit, delete or add claims before checking.

<p align="center"><img src="docs/screenshots/02-claims.png" width="720" alt="Editable list of extracted claims, each showing the span of the original text it came from"></p>

**Step 2: check against evidence.** The actual output for the demo corpus:

| Claim | Assessment | Why |
|---|---|---|
| The Eiffel Tower in Paris was completed in 1889. | ✓ Supported (2 independent sources) | Both passages state the same year |
| The Eiffel Tower in Paris is about 330 metres tall. | ✓ Supported (1 source) | Passage states the height |
| The Great Wall of China is visible to the naked eye from the Moon. | ✕ Contradicted | Passage: "…is **not** visible to the naked eye from the Moon" |
| Mount Everest is the highest mountain above sea level. | ✓ Supported | |
| Lake Verdan has a maximum depth of 112 metres. | ⇄ Conflicting | A 1998 survey says 112 m, a 2021 survey says 87 m |
| The Apollo 11 mission landed the first humans on the Moon in 1972. | ✕ Contradicted | Figure differs: passage says 20 July 1969 |
| Mars has two small moons. | ✓ Supported | |
| The city of Brindlemoor opened a new public library in 2019. | ? Insufficient evidence | Nothing relevant indexed, so unverified here, *not* false |

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/03-report.png" alt="Report summary counting claims per assessment"></td>
    <td width="50%"><img src="docs/screenshots/05-contradicted.png" alt="A contradicted claim with the passage showing the correct year and a warning"></td>
  </tr>
  <tr>
    <td align="center"><em>Report: counts per assessment, no whole-text verdict</em></td>
    <td align="center"><em>Contradicted: the differing figure is named</em></td>
  </tr>
</table>

> The demo corpus is **synthetic**: short documents written for the demo and labelled as such in the UI. Lake Verdan and Brindlemoor are fictional, there to show conflict and abstention.

## Check claims against your own document

After extracting the claims, choose **Add a document as evidence** (`.txt`, `.md` or `.html`, up to 5 files). To try it, use the fictional [`data/demo/sample_report.txt`](data/demo/sample_report.txt).

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/07-add-document.png" alt="The Add a document panel with sample_report.txt added"></td>
    <td width="50%"><img src="docs/screenshots/08-document-result.png" alt="A claim contradicted by the added document, with the exact sentence highlighted"></td>
  </tr>
  <tr>
    <td align="center"><em>Only this document is used as evidence</em></td>
    <td align="center"><em>The report says 2016, the claim says 2019</em></td>
  </tr>
</table>

"Supported" then means that the document says so, not that it is true.

## How it works

```mermaid
flowchart LR
    A[Text / file / URL] -->|sanitise, size limits,<br/>SSRF-safe fetch| B[Claim extraction<br/>local rules or LLM]
    B -->|Pydantic-validated,<br/>offsets into text| C[User reviews<br/>edit / delete / add]
    U[Your own document<br/>optional] -->|used alone,<br/>private to this analysis| D
    C --> D[Retrieval<br/>BM25 over stored passages<br/>+ optional search provider]
    D --> E[Rerank + per-passage stance<br/>inspectable signals]
    E --> F[Abstention policy<br/>stance + evidence coverage]
    F --> G[Explanation<br/>+ citation validation]
    G --> H[(Postgres:<br/>assessments, verbatim quotes,<br/>provenance, audit)]
    H --> I[Claim-by-claim report]
```

| Situation | Result |
|---|---|
| No relevant passage | **Insufficient evidence**, coverage *none* |
| Related passages, none conclusive | **Insufficient evidence**, coverage *weak* |
| Sources support *and* contradict | **Conflicting evidence**: no conclusion |
| Only support / only contradiction | **Supported** / **Contradicted**, coverage *limited* (1 source), *moderate* (2) or *strong* (3+) |

Instead of a probability, ProofCheck reports *evidence coverage*: how many independent sources address the claim. Details are in [docs/architecture.md](docs/architecture.md).

## Results

Evaluated on the **full FEVER dev set** (19,998 claims) in a closed-corpus setting of gold pages plus 20,000 random distractor pages. The rules and the model were frozen before the run, and the model was trained on FEVER train only. This set was already used once for error analysis, though, so it is no longer fully unseen.

| Metric | First version | Now |
|---|---|---|
| Stance macro-F1 (3-class) | 0.442 | **0.487** |
| Accuracy (one-class baseline: 0.333) | 0.459 | **0.506** |
| Precision of "supported" | 0.76 | 0.77 |
| Recall of "supported" | 0.31 | **0.42** |
| Precision of "contradicted" | 0.49 | **0.66** |
| Recall of "contradicted" | 0.29 | 0.25 (worse) |
| Correct abstention on NOT ENOUGH INFO | 0.77 | **0.84** |
| Abstention on verifiable claims | 0.61 | 0.61 |
| Evidence sentence Recall@5 / MRR | 0.730 / 0.606 | 0.730 / 0.606 |

The local pipeline is a **transparent baseline**, not a state-of-the-art FEVER system. Fixed rules decide the clear cases, and a small model trained on FEVER train weighs the signals for the rest. It still misses about three in four false claims, and about one in three "contradicted" results is wrong, so the UI warns about that on every contradicted claim. The full comparison is in [docs/evaluation_report.md](docs/evaluation_report.md).

## Quick start

Requirements: Docker Desktop. No API keys, no downloads.

```bash
git clone https://github.com/DavidRajM2006/ProofCheck.git
cd ProofCheck
docker compose up --build
```

Open **http://localhost:5173**, then click **Load demo text** → **Extract claims** → **Check claims against evidence**. The API docs are at http://localhost:8000/docs.

Everything runs as one Compose project named `proofcheck`, with three containers (`db`, `backend`, `frontend`), one network and one volume. It uses no bind mounts: code and sample data are copied into the images, so rebuild with `docker compose up --build` after changes. Stop with `docker compose down`; add `-v` to delete the database volume.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 (SQLite for tests) |
| Retrieval | Pure-Python BM25; provider interface for external search |
| Optional LLM | Anthropic Claude via structured outputs (`claude-opus-5-5`) |
| Frontend | React 19, TypeScript, Vite, Vitest + Testing Library |
| Ops | Docker Compose, GitHub Actions CI |

## Limitations

ProofCheck is an evidence-assessment aid, **not a definitive fact-check**. It doesn't detect all misinformation, and it only knows the sources it has indexed. Matching is lexical, so paraphrases are missed and context or implication is not understood. Source credibility is not scored, and the demo corpus is synthetic. The full list is in [docs/limitations.md](docs/limitations.md).

## Running without Docker

Backend (Python 3.12 recommended; 3.10+ should work):

```bash
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head            # uses DATABASE_URL, default sqlite:///./proofcheck.db
python -m scripts.seed_demo
uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev                     # proxies /api to http://localhost:8000
```

## Tests

```bash
# backend tests, as a one-off container in the same Compose project (removed afterwards)
docker compose run --rm --no-deps backend python -m pytest -p no:cacheprovider
# or locally: cd backend && pytest

# frontend (12 tests) + type check + production build
cd frontend && npm test && npm run typecheck && npm run build
```

What the tests cover: claim schema validation and provider fallback (`test_claim_schema.py`); abstention, conflicting sources and stance rules (`test_stance_abstention.py`); opposites, word order, negation, figures and names (`test_stance_rules.py`); the learned model (`test_stance_model.py`); documents added by users (`test_evidence_documents.py`); evidence provenance and citation integrity, including rejection of fabricated passages, altered quotes and LLM explanations that cite passages that were never retrieved (`test_provenance_citations.py`); SSRF and upload safety (`test_url_safety.py`); FEVER/LIAR import (`test_ingest.py`); and the full API flow with limits, rate limiting, mock-search labelling and the audit trail (`test_api.py`).

## Configuration

Copy `.env.example` to `.env`. Every setting is optional.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `local` | `local` = rule-based extraction/explanation. `anthropic` = Claude via structured outputs (needs `ANTHROPIC_API_KEY`) |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model used when `LLM_PROVIDER=anthropic` |
| `SEARCH_PROVIDER` | `none` | `mock` = fixture results from `data/demo/mock_search_results.json`, labelled MOCK everywhere. No live search ships with the MVP |
| `URL_FETCH_ENABLED` | `false` | Enables SSRF-protected URL ingestion |
| `MAX_TEXT_CHARS`, `MAX_UPLOAD_BYTES`, `MAX_CLAIMS`, `MAX_CLAIM_CHARS` | 50k / 1 MB / 40 / 500 | Input limits |
| `MAX_EVIDENCE_DOCUMENTS` | 5 | Documents a user can add to one analysis |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_HEAVY_PER_MINUTE` | 120 / 20 | Per-client limits; "heavy" = create analysis or run a check |

The UI header always shows which providers are actually active. If no API key is configured, it says "local rules", and external search reads "not configured" unless it has been set up.

Optional language model: set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`. The model is used only to extract claims and to word explanations. Its output must validate against the Pydantic schemas in `backend/app/schemas/llm.py`. An explanation that cites any passage ID that was not retrieved is discarded, and the local template is used instead. If the call fails, is refused or returns output that doesn't validate, ProofCheck falls back to the local rules. The model never decides the stance and never supplies quotes, URLs or dates.

## Datasets

See [docs/datasets.md](docs/datasets.md). Commands, run from `backend/` (or prefix with `docker compose exec backend`; inside the container the bundled samples are under `/data/samples/...`):

```bash
python -m scripts.import_data fever-wiki   /path/to/wiki-pages/wiki-001.jsonl
python -m scripts.import_data fever-claims /path/to/shared_task_dev.jsonl --split dev
python -m scripts.import_data liar         /path/to/liar_dataset/valid.tsv --split valid
# bundled synthetic samples (no download):
python -m scripts.import_data fever-wiki   ../data/samples/fever/wiki-pages-sample.jsonl --synthetic
python -m scripts.import_data fever-claims ../data/samples/fever/claims-sample.jsonl --split sample --synthetic
python -m scripts.import_data liar         ../data/samples/liar/liar-sample.tsv --split sample --synthetic
```

Benchmark labels are stored in `benchmark_claims` and are never used as truth for user claims.

## Benchmark

Run on the bundled sample:

```bash
python -m scripts.benchmark_fever \
  --wiki ../data/samples/fever/wiki-pages-sample.jsonl \
  --claims ../data/samples/fever/claims-sample.jsonl \
  --out ../docs/benchmark_results/fever_sample.md
```

All runs so far (full numbers in [docs/evaluation_report.md](docs/evaluation_report.md)):

| Run | Claims | Retrieval | Stance macro-F1 | Notes |
|---|---|---|---|---|
| **FEVER shared_task_dev**, closed corpus (gold pages + 20k random distractors) | 19,998 | sentence Recall@5 0.730, MRR 0.606 | **0.487** | current version; dev set already used once for error analysis; SUPPORTS precision 0.77, REFUTES precision 0.66; abstains on 61% of verifiable claims |
| Same, rule fixes without the model | 19,998 | same | 0.429 | SUPPORTS precision 0.78, REFUTES precision 0.68; abstains on 71% of verifiable claims |
| Same, first version of the rules | 19,998 | same | 0.442 | held-out; SUPPORTS precision 0.76, REFUTES precision 0.49; abstains on 61% of verifiable claims |
| Synthetic FEVER-format sample | 18 | Recall@5 1.0 | 0.933 | rules were developed alongside it, so not meaningful |

The local pipeline is a transparent baseline, not a competitive FEVER system. About one in three "contradicted" results is wrong, so the UI warns about that on every contradicted claim. To reproduce the FEVER run, see [docs/datasets.md](docs/datasets.md) (download, then `scripts/fever_subset.py`, then `scripts/benchmark_fever.py`).

## Documentation

- [docs/architecture.md](docs/architecture.md): pipeline, provider interfaces, data model, abstention policy
- [docs/datasets.md](docs/datasets.md): FEVER and LIAR schemas, licences, provenance
- [docs/evaluation_report.md](docs/evaluation_report.md): FEVER dev results and error analysis
- [docs/evaluation_report_template.md](docs/evaluation_report_template.md)
- [docs/limitations.md](docs/limitations.md): known limitations and risks

## Repository layout

```
backend/
  app/
    api/            FastAPI routes + response serialisation
    db/             SQLAlchemy models, session
    schemas/        Pydantic API schemas and LLM output schemas
    providers/llm/  LLMProvider interface, local rules, optional Anthropic provider
    providers/search/ SearchProvider interface + MockSearchProvider
    pipeline/       extraction, BM25 retrieval, stance/abstention, citation validation, orchestration
    ingest/         corpus, FEVER, LIAR importers
    security/       SSRF-safe URL fetch, HTML/upload sanitising, rate limiting
  alembic/          migrations
  scripts/          seed_demo, import_data, fever_subset, benchmark_fever, train_stance
  tests/
frontend/           React + TypeScript + Vite UI, Vitest tests
data/
  corpus/           synthetic demo evidence corpus (CC0)
  demo/             demo article, mock search fixtures
  samples/          synthetic FEVER-format and LIAR-format samples
docs/
docker-compose.yml
```

## License

[MIT](LICENSE) © 2026 David Raj. The bundled demo corpus and samples are CC0. FEVER and LIAR are not redistributed; see [docs/datasets.md](docs/datasets.md) for their terms.
