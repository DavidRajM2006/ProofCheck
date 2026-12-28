"""Application settings. All values can be overridden by environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./proofcheck.db"
    data_dir: Path = _REPO_ROOT / "data"

    # --- AI providers -------------------------------------------------------
    # "local" = deterministic rule-based extraction/explanation, no credentials needed.
    llm_provider: Literal["local", "anthropic"] = "local"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    llm_timeout_s: float = 60.0

    # --- External search ---------------------------------------------------
    # "none" = disabled. "mock" = fixture-backed demo results, clearly labelled as mock.
    search_provider: Literal["none", "mock"] = "none"

    # --- URL ingestion (off by default) ------------------------------------
    url_fetch_enabled: bool = False
    url_fetch_timeout_s: float = 8.0
    url_fetch_max_bytes: int = 2_000_000
    url_fetch_max_redirects: int = 3

    # --- Input limits --------------------------------------------------------
    max_text_chars: int = 50_000
    max_upload_bytes: int = 1_000_000
    max_claims: int = 40
    max_claim_chars: int = 500
    max_feedback_chars: int = 2_000
    max_evidence_documents: int = 5  # documents a user can add to one analysis

    # --- Rate limits (per client IP, per minute) ----------------------------
    rate_limit_per_minute: int = 120
    rate_limit_heavy_per_minute: int = 20

    # --- Retrieval -----------------------------------------------------------
    retrieval_top_k: int = 5
    retrieval_candidates: int = 20

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    @property
    def anthropic_configured(self) -> bool:
        return self.llm_provider == "anthropic" and bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
