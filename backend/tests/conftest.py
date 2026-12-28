from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import Base
from app.db.session import get_db, make_engine
from app.ingest.corpus import import_corpus_jsonl
from app.main import create_app
from app.pipeline.retrieval import LocalBM25Retriever
from app.security.rate_limit import limiter

DATA = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[2] / "data")


@pytest.fixture()
def settings() -> Settings:
    return Settings(database_url="sqlite://", data_dir=DATA, llm_provider="local", search_provider="none")


@pytest.fixture()
def engine():
    eng = make_engine("sqlite://")
    Base.metadata.create_all(eng)
    LocalBM25Retriever.invalidate()
    limiter.reset()
    yield eng
    eng.dispose()
    LocalBM25Retriever.invalidate()


@pytest.fixture()
def SessionLocal(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def db(SessionLocal) -> Session:
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def seeded_db(db) -> Session:
    import_corpus_jsonl(db, DATA / "corpus" / "demo_corpus.jsonl")
    db.commit()
    LocalBM25Retriever.invalidate()
    return db


def make_client(settings: Settings, SessionLocal) -> TestClient:
    app = create_app(settings)

    def _get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    return TestClient(app)


@pytest.fixture()
def client(settings, SessionLocal, seeded_db) -> TestClient:
    return make_client(settings, SessionLocal)
