"""Exa Search: dated web and news results with short highlights.

Results keep the fields signals and search roles already read (title, url,
content, published_date), the fields Tavily gave before slice 26d.
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.integrations.exa.client import cost_of, exa_request
from app.tracing import set_json_output, tool_span, trace_url

CONTENT_CHARS = 800
Category = Literal["news", "company"]


class SearchResult(BaseModel):
    title: str = ""
    url: str
    content: str = ""
    score: float | None = None
    published_date: str | None = None


class SearchOutcome(BaseModel):
    results: list[SearchResult]
    cost_dollars: float | None = None


def search_body(
    query: str,
    num_results: int,
    category: Category | None,
    start_published: date | datetime | None,
    include_domains: list[str] | None,
    exclude_domains: list[str] | None,
) -> dict[str, Any]:
    # Optional filters are only sent when set.
    body: dict[str, Any] = {
        "query": query,
        "numResults": num_results,
        "type": "auto",
        "contents": {"highlights": {"maxCharacters": CONTENT_CHARS}},
    }
    if category:
        body["category"] = category
    if start_published:
        body["startPublishedDate"] = start_published.isoformat()
    if include_domains:
        body["includeDomains"] = include_domains
    if exclude_domains:
        body["excludeDomains"] = exclude_domains
    return body


def to_result(raw: dict[str, Any]) -> SearchResult:
    highlights = raw.get("highlights") or []
    content = " ... ".join(h.strip() for h in highlights if h and h.strip())
    return SearchResult(
        title=raw.get("title") or "",
        url=raw["url"],
        content=content[:CONTENT_CHARS],
        score=raw.get("score"),
        published_date=raw.get("publishedDate"),
    )


def search_output(outcome: SearchOutcome) -> list[dict[str, Any]]:
    # What a span may show: masked URLs and dates, never page text.
    return [
        {"url": trace_url(r.url), "published": r.published_date}
        for r in outcome.results
    ]


async def search(
    query: str,
    *,
    num_results: int = 10,
    category: Category | None = None,
    start_published: date | datetime | None = None,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
) -> SearchOutcome:
    body = search_body(
        query, num_results, category, start_published, include_domains, exclude_domains
    )
    with tool_span("exa.search", query) as span:
        span.set_attribute("search.num_results", num_results)
        if category:
            span.set_attribute("search.category", category)
        if start_published:
            span.set_attribute("search.start_published", start_published.isoformat())
        if include_domains:
            span.set_attribute("search.include_domains", include_domains)
        if exclude_domains:
            span.set_attribute("search.exclude_domains", len(exclude_domains))
        data = await exa_request("POST", "/search", None, body=body)
        results = [to_result(r) for r in data.get("results") or [] if r.get("url")]
        outcome = SearchOutcome(results=results, cost_dollars=cost_of(data))
        span.set_attribute("result_count", len(results))
        if outcome.cost_dollars is not None:
            span.set_attribute("exa.cost_dollars", outcome.cost_dollars)
        set_json_output(span, search_output(outcome))
    return outcome
