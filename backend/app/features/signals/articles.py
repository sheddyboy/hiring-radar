"""News articles about one company: which belong to it, and as LLM sources.

An article counts when it is on, or names, one of the company's domains.
Press rarely prints a web address, so an article that names the company but
not a domain is compared with the company's homepage by one LLM call.
"""

from typing import Any

from app.features.companies.domains import domain_from_url
from app.features.companies.sources import BLOCKED_DOMAINS
from app.features.companies.website import page_key
from app.features.signals import prompts
from app.features.signals.shapes import ArticleMatches
from app.integrations.exa.search import SearchResult
from app.integrations.llm import call_llm

MAX_SNIPPET = prompts.MAX_SNIPPET
MAX_TITLE = 200


def anchored(result: SearchResult, anchors: list[str]) -> bool:
    # On the company's own domain, or the text names one of its domains.
    if domain_from_url(result.url) in anchors:
        return True
    text = f"{result.title} {result.content}".lower()
    return any(anchor in text for anchor in anchors)


def add_source(
    sources: dict[str, dict[str, Any]], result: SearchResult, kind: str
) -> None:
    # A page found twice (with and without "www.") is sent once.
    if page_key(result.url) in {page_key(url) for url in sources}:
        return
    sources[result.url] = {
        "url": result.url,
        "type": kind,
        "text": f"{result.title}. {result.content}"[:MAX_SNIPPET],
        "published_at": result.published_date,
    }


def news_sources(
    news: list[SearchResult], anchors: list[str]
) -> tuple[dict[str, dict[str, Any]], int, list[SearchResult]]:
    # Returns (sources by URL, blocked count, unanchored results). Unanchored
    # results may still be kept by the same-company check.
    sources: dict[str, dict[str, Any]] = {}
    blocked = 0
    unanchored: list[SearchResult] = []
    for r in news:
        if domain_from_url(r.url) in BLOCKED_DOMAINS:
            blocked += 1
        elif not anchored(r, anchors):
            unanchored.append(r)
        else:
            on_site = domain_from_url(r.url) in anchors
            add_source(sources, r, "website" if on_site else "news")
    return sources, blocked, unanchored


async def same_company_articles(
    company: dict[str, Any],
    home: dict | None,
    unanchored: list[SearchResult],
    found: dict[str, Any],
) -> list[SearchResult]:
    # Press rarely prints a web address, so an article that names the company
    # but not its domain is compared with the homepage by one LLM call. Every
    # unanchored result goes to the trace with the outcome of that check.
    name, domain = company["name"], company["domain"]
    entries = [
        {"url": r.url, "title": r.title[:MAX_TITLE], "check": "name_not_in_text"}
        for r in unanchored
    ]
    found["report"]["unanchored_results"] = entries
    candidates = [
        (r, e)
        for r, e in zip(unanchored, entries, strict=True)
        if name.lower() in f"{r.title} {r.content}".lower()
    ]
    if not candidates:
        return []
    # A homepage with no title or description (just the domain) says nothing
    # to compare with.
    if home is None or home["extract"] == domain:
        for _, entry in candidates:
            entry["check"] = "no_homepage"
        return []
    articles = [
        {"url": r.url, "text": f"{r.title}. {r.content}"} for r, _ in candidates
    ]
    messages = prompts.match_articles(name, domain, home["extract"], articles)
    reply, usage = await call_llm("match_articles", "fast", ArticleMatches, messages)
    for key, value in usage.items():
        found["counts"][key] += value
    verdicts = {page_key(a.url): a for a in reply.articles} if reply else {}
    kept = []
    for result, entry in candidates:
        verdict = verdicts.get(page_key(result.url))
        if reply is None:
            entry["check"] = "no_reply"
        elif verdict and verdict.same_company:
            entry.update(check="same_company", reason=verdict.reason)
            kept.append(result)
        else:
            entry["check"] = "different_company"
            entry["reason"] = verdict.reason if verdict else "not in the reply"
    found["counts"]["articles_matched"] += len(kept)
    return kept
