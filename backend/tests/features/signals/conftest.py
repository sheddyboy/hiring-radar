"""Fakes for signals tests: Exa news from a saved fixture, the homepage and the
LLM. No network or database."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from app.features.signals import gather
from app.integrations import llm
from app.integrations.exa.search import SearchOutcome, to_result
from tests.conftest import load_fixture
from tests.fake_llm import fake_llm

DOMAIN = "northwindpay.co.uk"
NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)
SERIES_B = "https://news.example.com/northwind-pay-series-b"
CFO = "https://fintech.example.com/northwind-pay-cfo"
AU = "https://au-news.example.com/northwind-pay-group"


def budget(cap: float = 10.0) -> dict[str, Any]:
    # A run's search budget (spend.search_budget), generous unless set.
    return {"cap": cap, "spent": 0.0, "searches": 0, "skipped": 0, "reported": True}


def company(**values: Any) -> dict[str, Any]:
    row = {
        "id": uuid4(),
        "name": "Northwind Pay",
        "domain": DOMAIN,
        "signals_checked_at": None,
    }
    return row | values


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    w: dict[str, Any] = {
        "replies": {},
        "llm_calls": [],
        "llm_names": [],
        "searches": [],  # (query, options)
        "search_error": None,
        "home_calls": [],
        "home": {
            "url": f"https://{DOMAIN}/",
            "html": "<title>Northwind Pay</title>"
            '<meta name="description" content="Payments for small businesses.">',
        },
    }
    monkeypatch.setattr(
        llm, "get_llm", fake_llm(w["replies"], w["llm_calls"], w["llm_names"])
    )

    async def search(query, **options):
        w["searches"].append((query, options))
        if w["search_error"]:
            raise w["search_error"]
        raw = load_fixture("exa_search_news.json")
        return SearchOutcome(
            results=[to_result(r) for r in raw["results"]],
            cost_dollars=raw["costDollars"]["total"],
        )

    async def fetch_page(url):
        w["home_calls"].append(url)
        return w["home"]

    monkeypatch.setattr(gather.exa_search, "search", search)
    monkeypatch.setattr(gather, "fetch_page", fetch_page)
    return w
