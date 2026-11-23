from datetime import UTC, datetime

import httpx

from app.features.signals.gather import gather_company
from app.features.signals.shapes import ArticleMatch, ArticleMatches, Signal, SignalList
from tests.features.signals.conftest import (
    AU,
    CFO,
    DOMAIN,
    NOW,
    SERIES_B,
    budget,
    company,
)


def signal(kind: str, url: str, quote: str, summary: str = "Something") -> Signal:
    return Signal(kind=kind, summary=summary, source_url=url, quote=quote)


def matches(*same: str) -> ArticleMatches:
    return ArticleMatches(
        articles=[
            ArticleMatch(url=url, same_company=url in same, reason="checked")
            for url in (CFO, AU)
        ]
    )


async def test_keeps_quoted_signals_with_article_dates(world) -> None:
    world["replies"]["ArticleMatches"] = matches(CFO)
    world["replies"]["SignalList"] = SignalList(
        signals=[
            signal("funding", SERIES_B, "raised a $40m Series B", "Raised $40m."),
            signal("expansion", SERIES_B, "plans to open an office in Berlin"),
            signal("leadership_hire", CFO, "appointed a new chief financial officer"),
        ]
    )
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    assert found["complete"]
    kinds = [(s["kind"], s["source_url"]) for s in found["signals"]]
    assert kinds == [
        ("funding", SERIES_B),
        ("expansion", SERIES_B),
        ("leadership_hire", CFO),
    ]
    # Dates come from the article, ISO or RFC 2822.
    assert found["signals"][0]["published_at"] == datetime(2026, 10, 14, tzinfo=UTC)
    assert found["signals"][2]["published_at"] == datetime(2026, 11, 3, 9, tzinfo=UTC)
    # One evidence row per article, however many signals it holds.
    assert [e["source_url"] for e in found["evidence"]] == [SERIES_B, CFO]
    assert all(e["source_type"] == "news" for e in found["evidence"])
    assert found["counts"]["articles_matched"] == 1


async def test_drops_undated_old_blocked_and_other_companies(world) -> None:
    world["replies"]["ArticleMatches"] = matches(CFO)
    world["replies"]["SignalList"] = SignalList(signals=[])
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    report = found["report"]
    # The hiring article has no date and the seed round is from 2024.
    assert found["counts"]["articles_dated_out"] == 2
    assert report["blocked"] == 1  # linkedin.com
    checks = {e["url"]: e["check"] for e in report["unanchored_results"]}
    assert checks == {CFO: "same_company", AU: "different_company"}
    assert world["llm_calls"] == ["ArticleMatches", "SignalList"]
    assert report["sources_sent"] == 2  # the Series B article and the CFO article
    assert world["home_calls"] == [f"https://{DOMAIN}"]


async def test_invented_quotes_and_unknown_sources_are_dropped(world) -> None:
    world["replies"]["ArticleMatches"] = matches()
    world["replies"]["SignalList"] = SignalList(
        signals=[
            signal("funding", SERIES_B, "raised $100m"),
            signal("acquisition", "https://made-up.example.com/", "bought"),
            signal("funding", f"{SERIES_B}/", "raised a $40m Series B"),
            signal("funding", SERIES_B, "led by Example Ventures"),
        ]
    )
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    reasons = [d["reason"] for d in found["report"]["dropped"]]
    assert reasons == ["quote_not_found", "unknown_source"]
    # A trailing slash still finds the article, and a second quote for the same
    # kind and article is one signal.
    assert [(s["kind"], s["source_url"]) for s in found["signals"]] == [
        ("funding", SERIES_B)
    ]
    assert found["counts"]["dropped"] == 2


async def test_first_check_looks_back_a_year_then_a_month(world) -> None:
    world["replies"]["SignalList"] = SignalList(signals=[])
    await gather_company(company(), [DOMAIN], [], NOW, budget())
    await gather_company(company(signals_checked_at=NOW), [DOMAIN], [], NOW, budget())
    today = datetime.now(UTC).date()
    days = [(today - o["start_published"]).days for _, o in world["searches"]]
    assert days == [365, 31]
    query, options = world["searches"][0]
    assert query.startswith("News about Northwind Pay (northwindpay.co.uk)")
    assert options["category"] == "news"
    assert "crunchbase.com" in options["exclude_domains"]


async def test_spent_budget_skips_the_search(world) -> None:
    found = await gather_company(company(), [DOMAIN], [], NOW, budget(cap=0))
    assert world["searches"] == []
    assert found["complete"] is False
    assert found["report"]["note"] == "budget_skipped"


async def test_searches_are_charged_to_the_budget(world) -> None:
    world["replies"]["SignalList"] = SignalList(signals=[])
    spend = budget()
    await gather_company(company(), [DOMAIN], [], NOW, spend)
    assert spend["searches"] == 1
    assert spend["spent"] == 0.007


async def test_known_signals_go_to_the_prompt(world, monkeypatch) -> None:
    seen = []

    def reply(messages):
        seen.append(messages[1].content)
        return SignalList(signals=[])

    world["replies"]["SignalList"] = reply
    known = [
        {
            "kind": "funding",
            "published_at": datetime(2026, 10, 14, tzinfo=UTC),
            "summary": "Raised a $40m Series B.",
        }
    ]
    await gather_company(company(), [DOMAIN], known, NOW, budget())
    assert "- funding (2026-10-14): Raised a $40m Series B." in seen[0]


async def test_failed_search_is_incomplete_and_skips_the_llm(world) -> None:
    world["search_error"] = httpx.ConnectError("down")
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    assert not found["complete"]
    assert found["report"]["note"] == "search_failed"
    assert found["counts"]["search_failures"] == 1
    assert world["llm_calls"] == []


async def test_no_llm_reply_is_incomplete(world) -> None:
    world["replies"]["ArticleMatches"] = matches()
    world["replies"]["SignalList"] = None
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    assert not found["complete"]
    assert found["report"]["note"] == "llm_no_reply"
    assert found["signals"] == []


async def test_no_homepage_keeps_only_anchored_articles(world) -> None:
    world["home"] = None
    world["replies"]["SignalList"] = SignalList(signals=[])
    found = await gather_company(company(), [DOMAIN], [], NOW, budget())
    assert found["report"]["homepage"] == "did_not_load"
    assert found["report"]["sources_sent"] == 1
    assert "ArticleMatches" not in world["llm_calls"]
