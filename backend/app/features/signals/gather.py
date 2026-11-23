"""Finds hiring signals in recent news about one company. Network only, no
database, so many companies can be checked at once while the handler writes
one at a time.

Same anchoring as enrichment: an article counts only when it names one of the
company's domains, or names the company and one LLM check against the homepage
says it is the same business. Articles with no date, or older than
signals_max_age_days, are dropped. Each signal must quote its article, or it
is dropped. Each company gets one "signals.company" span saying what was kept
and what was dropped, and why."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.config import get_settings
from app.features.companies.enrichment.facts import MAX_TRACE_QUOTE, quoted_source
from app.features.companies.evidence import parse_date
from app.features.companies.sources import BLOCKED_DOMAINS
from app.features.companies.website import fetch_page, page_extract
from app.features.signals import prompts
from app.features.signals.articles import (
    add_source,
    news_sources,
    same_company_articles,
)
from app.features.signals.shapes import SignalList
from app.features.spend import search_budget
from app.integrations.exa import search as exa_search
from app.integrations.exa.search import SearchResult
from app.integrations.llm import call_llm
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

COUNTS = (
    "searches",
    "search_failures",
    "articles_dated_out",
    "dropped",
    "articles_matched",
    "llm_calls",
    "input_tokens",
    "output_tokens",
)
MAX_SUMMARY = 300


def news_query(company: dict[str, Any]) -> str:
    # Exa matches meaning, not quoted keywords, so the company is described.
    return (
        f"News about {company['name']} ({company['domain']}): funding, hiring, "
        "expansion, leadership or acquisition"
    )


async def news_search(
    company: dict[str, Any], found: dict[str, Any], budget: dict[str, Any]
) -> list[SearchResult] | None:
    # None means the search failed or the budget is spent. The first check
    # looks back a year, later weekly checks a month, which overlaps the gap
    # between runs.
    if not search_budget.can_search(budget):
        found["report"]["note"] = "budget_skipped"
        return None
    found["counts"]["searches"] += 1
    first = company.get("signals_checked_at") is None
    since = datetime.now(UTC) - timedelta(days=365 if first else 31)
    try:
        outcome = await exa_search.search(
            news_query(company),
            num_results=get_settings().signals_results_per_query,
            category="news",
            start_published=since.date(),
            exclude_domains=list(BLOCKED_DOMAINS),
        )
    except httpx.HTTPError as exc:
        logger.warning("Signals search failed: %s", type(exc).__name__)
        found["counts"]["search_failures"] += 1
        return None
    search_budget.charge(budget, outcome.cost_dollars)
    return outcome.results


def recent(
    results: list[SearchResult], now: datetime, found: dict[str, Any]
) -> list[SearchResult]:
    # A signal needs a date, and an old one is no signal.
    oldest = now - timedelta(days=get_settings().signals_max_age_days)
    kept = []
    for result in results:
        published = parse_date(result.published_date)
        if (
            published is None
            or published < oldest
            or published > now + timedelta(days=1)
        ):
            found["counts"]["articles_dated_out"] += 1
            found["report"]["dated_out"].append(
                {"url": result.url, "published_date": result.published_date}
            )
        else:
            kept.append(result)
    return kept


async def homepage(company: dict[str, Any]) -> dict[str, str] | None:
    # Title and description, for the same-company check on articles that name
    # the company but not its domain.
    page = await fetch_page(f"https://{company['domain']}")
    if page is None:
        return None
    return {
        "url": page["url"],
        "extract": page_extract(page["html"], company["domain"]),
    }


def names_company(company: dict[str, Any], results: list[SearchResult]) -> bool:
    name = company["name"].lower()
    return any(name in f"{r.title} {r.content}".lower() for r in results)


def drop(found: dict[str, Any], kind: str, url: str, quote: str, reason: str) -> None:
    found["report"]["dropped"].append(
        {
            "kind": kind,
            "source_url": url,
            "quote": quote[:MAX_TRACE_QUOTE],
            "reason": reason,
        }
    )


def apply_signals(
    reply: SignalList, sources: dict[str, dict[str, Any]], found: dict[str, Any]
) -> None:
    # Keeps signals whose article we supplied and whose quote is in its text.
    # Each kept article also becomes news evidence; the signal links to it.
    seen: set[tuple[str, str]] = set()
    for signal in reply.signals:
        source, reason = quoted_source(signal.source_url, signal.quote, sources)
        summary = " ".join(signal.summary.split())[:MAX_SUMMARY]
        if source is None:
            drop(found, signal.kind, signal.source_url, signal.quote, reason or "")
            continue
        if not summary:
            drop(found, signal.kind, signal.source_url, signal.quote, "no_summary")
            continue
        key = (signal.kind, source["url"])
        if key in seen:
            continue
        seen.add(key)
        found["signals"].append(
            {
                "kind": signal.kind,
                "summary": summary,
                "published_at": parse_date(source["published_at"]),
                "source_url": source["url"],
            }
        )
        if source["url"] not in {e["source_url"] for e in found["evidence"]}:
            found["evidence"].append(
                {
                    "source_url": source["url"],
                    "source_type": "news",
                    "extract": source["text"],
                    "published_at": source["published_at"],
                }
            )
    found["counts"]["dropped"] = len(found["report"]["dropped"])


async def gather(
    company: dict[str, Any],
    anchors: list[str],
    known: list[dict[str, Any]],
    now: datetime,
    budget: dict[str, Any],
) -> dict[str, Any]:
    # Returns {company, signals, evidence, counts, report, complete}.
    found: dict[str, Any] = {
        "company": company,
        "signals": [],
        "evidence": [],
        "counts": dict.fromkeys(COUNTS, 0),
        "report": {
            "anchors": anchors,
            "first_check": company.get("signals_checked_at") is None,
            "results": 0,
            "dated_out": [],
            "blocked": 0,
            "unanchored": 0,
            "unanchored_results": [],
            "homepage": "not_needed",
            "sources_sent": 0,
            "kept": [],
            "dropped": [],
            "note": None,
        },
        "complete": True,
    }
    report = found["report"]
    results = await news_search(company, found, budget)
    if results is None:
        report["note"] = report.get("note") or "search_failed"
        found["complete"] = False
        return found
    report["results"] = len(results)
    dated = recent(results, now, found)
    sources, report["blocked"], unanchored = news_sources(dated, anchors)
    report["unanchored"] = len(unanchored)
    if unanchored and names_company(company, unanchored):
        home = await homepage(company)
        report["homepage"] = "loaded" if home else "did_not_load"
        for article in await same_company_articles(company, home, unanchored, found):
            add_source(sources, article, "news")
    if not sources:
        report["note"] = "no_articles"
        return found
    report["sources_sent"] = len(sources)
    messages = prompts.extract_signals(
        company["name"], company["domain"], list(sources.values()), known
    )
    reply, usage = await call_llm("extract_signals", "fast", SignalList, messages)
    for key, value in usage.items():
        found["counts"][key] += value
    if reply is None:
        # Try again next run rather than wait a week.
        report["note"] = "llm_no_reply"
        found["complete"] = False
        return found
    apply_signals(reply, sources, found)
    report["kept"] = [
        {"kind": s["kind"], "source_url": s["source_url"], "summary": s["summary"]}
        for s in found["signals"]
    ]
    return found


async def gather_company(
    company: dict[str, Any],
    anchors: list[str],
    known: list[dict[str, Any]],
    now: datetime,
    budget: dict[str, Any],
) -> dict[str, Any]:
    name, domain = company["name"], company["domain"]
    with chain_span("signals.company", f"{name} ({domain})") as span:
        span.set_attribute("company.id", str(company["id"]))
        span.set_attribute("company.domain", domain)
        found = await gather(company, anchors, known, now, budget)
        set_json_output(span, found["report"])
    return found
