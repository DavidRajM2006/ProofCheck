"""External search provider interface.

No live web search ships with the MVP. `MockSearchProvider` returns fixture documents from
`data/demo/mock_search_results.json`; every result is stored with origin="mock_search" and
search_provider="mock" and is labelled as a mock result in the UI. To add a real provider,
implement `SearchProvider.search` and register it in `get_search_provider`."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.pipeline.text import content_tokens


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str | None
    publisher: str | None
    domain: str | None
    published_date: str | None
    text: str  # full text as retrieved; stored verbatim
    licence: str | None
    provenance_note: str
    is_synthetic: bool


class SearchProvider(ABC):
    name: str = "base"
    is_mock: bool = False

    @abstractmethod
    def search(self, query: str, limit: int = 5) -> list[SearchResult]: ...


class MockSearchProvider(SearchProvider):
    name = "mock"
    is_mock = True

    def __init__(self, fixture_path: Path) -> None:
        self._docs: list[dict] = []
        if fixture_path.exists():
            self._docs = json.loads(fixture_path.read_text(encoding="utf-8"))

    def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        q = set(content_tokens(query))
        scored = []
        for d in self._docs:
            overlap = len(q & set(content_tokens(d["title"] + " " + d["text"])))
            if overlap >= 2:
                scored.append((overlap, d))
        scored.sort(key=lambda x: -x[0])
        return [
            SearchResult(
                title=d["title"],
                url=d.get("url"),
                publisher=d.get("publisher"),
                domain=d.get("domain"),
                published_date=d.get("published_date"),
                text=d["text"],
                licence=d.get("licence"),
                provenance_note="MOCK search fixture (not a live web result): " + d.get("provenance_note", ""),
                is_synthetic=True,
            )
            for _, d in scored[:limit]
        ]


def get_search_provider(settings: Settings) -> SearchProvider | None:
    if settings.search_provider == "mock":
        return MockSearchProvider(settings.data_dir / "demo" / "mock_search_results.json")
    return None
