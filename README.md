# ProofCheck (MVP)

ProofCheck takes a piece of text and checks each factual claim in it against evidence it can retrieve. It never labels a whole article "true" or "fake". For each claim it shows:

- the exact passages it found, with the source's title, publisher/domain, date (if known), link (if one exists) and provenance;
- a stance: **SUPPORTS**, **REFUTES**, **MIXED** (sources conflict) or **INSUFFICIENT** (unverified here);
- the **evidence coverage** (none / weak / limited / moderate / strong) and the limitations of the assessment.

It abstains (MIXED or INSUFFICIENT) whenever evidence is missing, weak or conflicting. It shows no numeric confidence, because the system is not calibrated.

> ProofCheck is an evidence-assessment aid, not a definitive fact-check. It does not detect all misinformation. It knows only the sources it has indexed, plus a search provider if one is configured.

## Quick start (Docker, no credentials, no downloads)

```bash
docker compose up --build
```

- UI: http://localhost:5173
- API: http://localhost:8000 (OpenAPI docs at http://localhost:8000/docs)

On startup the backend runs the Alembic migrations against Postgres and loads the synthetic demo corpus (13 sources). In the UI, click **Load demo text** → **Extract claims** → **Check claims against evidence**. You should get these results:

| Claim (from `data/demo/demo_article.txt`) | Result |
|---|---|
| The Eiffel Tower in Paris was completed in 1889. | SUPPORTS (moderate: 2 sources) |
| The Eiffel Tower in Paris is about 330 metres tall. | SUPPORTS (limited: 1 source) |
| The Great Wall of China is visible to the naked eye from the Moon. | REFUTES |
| Mount Everest is the highest mountain above sea level. | SUPPORTS |
| Lake Verdan has a maximum depth of 112 metres. | MIXED (two fictional surveys disagree) |
| The Apollo 11 mission landed the first humans on the Moon in 1972. | REFUTES (figure differs: 1969) |
| Mars has two small moons. | SUPPORTS |
| The city of Brindlemoor opened a new public library in 2019. | INSUFFICIENT (no evidence) |

The opinion sentence ("most beautiful monument") and the question are skipped, because they are not checkable claims.

If Docker Desktop hangs on bind mounts from your drive: this setup uses none. Code and data are copied into the images, so rebuild with `docker compose up --build` after you change them.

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
# backend (80 tests), inside the image
docker build -t proofcheck-backend -f backend/Dockerfile .
docker run --rm proofcheck-backend python -m pytest -p no:cacheprovider
# or locally: cd backend && pytest

# frontend (8 tests) + type check + production build
cd frontend && npm test && npm run typecheck && npm run build
```

What the tests cover: claim schema validation and provider fallback (`test_claim_schema.py`); abstention, conflicting sources and stance rules (`test_stance_abstention.py`); evidence provenance and citation integrity, including rejection of fabricated passages, altered quotes and LLM explanations that cite passages that were never retrieved (`test_provenance_citations.py`); SSRF and upload safety (`test_url_safety.py`); FEVER/LIAR import (`test_ingest.py`); and the full API flow with limits, rate limiting, mock-search labelling and the audit trail (`test_api.py`).

## Configuration

Copy `.env.example` to `.env`. Every setting is optional.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `local` | `local` = rule-based extraction/explanation. `anthropic` = Claude via structured outputs (needs `ANTHROPIC_API_KEY`) |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model used when `LLM_PROVIDER=anthropic` |
| `SEARCH_PROVIDER` | `none` | `mock` = fixture results from `data/demo/mock_search_results.json`, labelled MOCK everywhere. No live search ships with the MVP |
| `URL_FETCH_ENABLED` | `false` | Enables SSRF-protected URL ingestion |
| `MAX_TEXT_CHARS`, `MAX_UPLOAD_BYTES`, `MAX_CLAIMS`, `MAX_CLAIM_CHARS` | 50k / 1 MB / 40 / 500 | Input limits |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_HEAVY_PER_MINUTE` | 120 / 20 | Per-client limits; "heavy" = create analysis or run a check |

The UI header always shows which providers are actually active. If no API key is configured, it says "local rules", and external search reads "not configured" unless it has been set up.

Optional language model: set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`. The model is used only to extract claims and to word explanations. Its output must validate against the Pydantic schemas in `backend/app/schemas/llm.py`. An explanation that cites any passage ID that was not retrieved is discarded, and the local template is used instead. If the call fails, is refused or returns output that doesn't validate, ProofCheck falls back to the local rules. The model never decides the stance and never supplies quotes, URLs or dates.

## Datasets

See [docs/datasets.md](docs/datasets.md). Commands, run from `backend/` (or prefix with `docker compose exec backend`):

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

```bash
python -m scripts.benchmark_fever \
  --wiki ../data/samples/fever/wiki-pages-sample.jsonl \
  --claims ../data/samples/fever/claims-sample.jsonl \
  --out ../docs/benchmark_results/fever_sample.md
```

The only results run so far are on the 18-claim **synthetic** FEVER-format sample: [docs/benchmark_results/fever_sample.md](docs/benchmark_results/fever_sample.md) (stance macro-F1 0.782, correct abstention on all 4 NEI claims, over-abstention on 4 of 14 verifiable claims). The sample is tiny, its pages are fictional, and it was written alongside the rules, so it is **not** a held-out estimate of real FEVER performance. No results on the real FEVER dataset have been produced yet. Use [docs/evaluation_report_template.md](docs/evaluation_report_template.md) to report a real run.

## Documentation

- [docs/architecture.md](docs/architecture.md): pipeline, provider interfaces, data model, abstention policy
- [docs/datasets.md](docs/datasets.md): FEVER and LIAR schemas, licences, provenance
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
  scripts/          seed_demo, import_data, benchmark_fever
  tests/
frontend/           React + TypeScript + Vite UI, Vitest tests
data/
  corpus/           synthetic demo evidence corpus (CC0)
  demo/             demo article, mock search fixtures
  samples/          synthetic FEVER-format and LIAR-format samples
docs/
docker-compose.yml
```
