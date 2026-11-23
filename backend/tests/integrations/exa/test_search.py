import json
from datetime import date

import httpx
import pytest

from app.integrations.exa.search import search
from tests.conftest import load_fixture

PERSON = "https://www.linkedin.com/in/someone"


async def test_search_parses_dated_results(mock_http, api_keys) -> None:
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("exa_search_news.json"))
    )
    outcome = await search('"Northwind Pay"', category="news")

    first = outcome.results[0]
    assert first.url == "https://news.example.com/northwind-pay-series-b"
    assert first.published_date == "2026-10-14T00:00:00.000Z"
    assert first.content.startswith("London payments start-up Northwind Pay")
    assert outcome.cost_dollars == pytest.approx(0.007)
    request = seen[0]
    assert request.url.path == "/search"
    assert request.headers["x-api-key"] == "exa-test-key"


async def test_search_sends_filters_only_when_set(mock_http, api_keys) -> None:
    seen = mock_http(lambda req: httpx.Response(200, json={"results": []}))
    await search("plain")
    await search(
        "news",
        num_results=5,
        category="news",
        start_published=date(2026, 10, 21),
        include_domains=["acme.com"],
        exclude_domains=["linkedin.com"],
    )

    plain, filtered = (json.loads(r.content) for r in seen)
    optional = {"category", "startPublishedDate", "includeDomains", "excludeDomains"}
    assert optional.isdisjoint(plain)
    assert plain["contents"] == {"highlights": {"maxCharacters": 800}}
    assert filtered["numResults"] == 5
    assert filtered["category"] == "news"
    assert filtered["startPublishedDate"] == "2026-10-21"
    assert filtered["includeDomains"] == ["acme.com"]
    assert filtered["excludeDomains"] == ["linkedin.com"]


async def test_search_joins_and_caps_highlights(mock_http, api_keys) -> None:
    raw = {
        "results": [
            {"url": "https://a.com", "highlights": ["One.", " ", "Two."]},
            {"url": "https://b.com", "highlights": ["x" * 900]},
            {"title": "no url"},
        ]
    }
    mock_http(lambda req: httpx.Response(200, json=raw))
    outcome = await search("q")

    assert [r.content for r in outcome.results][0] == "One. ... Two."
    assert len(outcome.results[1].content) == 800
    assert len(outcome.results) == 2
    assert outcome.cost_dollars is None


async def test_search_span_masks_people_pages(mock_http, api_keys, spans) -> None:
    raw = {
        "results": [{"url": PERSON, "title": "Someone"}],
        "costDollars": {"total": 0.005},
    }
    mock_http(lambda req: httpx.Response(200, json=raw))
    await search("q", category="news", exclude_domains=["a.com", "b.com"])

    (span,) = spans.get_finished_spans()
    assert span.name == "exa.search"
    assert span.attributes["search.category"] == "news"
    assert span.attributes["search.exclude_domains"] == 2
    assert span.attributes["result_count"] == 1
    assert span.attributes["exa.cost_dollars"] == pytest.approx(0.005)
    output = json.loads(span.attributes["output.value"])
    assert output == [{"url": "linkedin.com (not a company page)", "published": None}]
