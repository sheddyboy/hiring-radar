from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.features.vacancies.search_prompts import SearchRole, SearchRoleList
from app.features.vacancies.sources import search
from app.integrations import llm
from app.integrations.exa.search import SearchOutcome, SearchResult, to_result
from tests.conftest import load_fixture
from tests.fake_llm import fake_llm

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)
DOMAIN = "monzo.com"
GC = "https://jobs.generalcatalyst.com/companies/monzo/jobs/99117374-data-director-growth-and-marketing"
TAX = "https://wfh.team/job/33892-senior-director-of-global-tax-monzo"
INDEED = "https://uk.indeed.com/q-monzo-bank-part-time-jobs.html"
HAYS = "https://www.hays.co.uk/job/head-of-finance-fintech-123"
OTHER = "https://jobs.example.com/head-of-data-acme"


def company(**values: Any) -> dict[str, Any]:
    return {"id": uuid4(), "name": "Monzo", "domain": DOMAIN} | values


def role(url: str, title: str, quote: str, posted_by: str = "unknown") -> SearchRole:
    return SearchRole(
        url=url,
        title=title,
        location=None,
        workplace_model=None,
        posted_by=posted_by,
        quote=quote,
    )


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    w: dict[str, Any] = {
        "replies": {},
        "llm_calls": [],
        "prompts": [],
        "searches": [],
        "error": None,
        "extra": [],
    }

    async def fake_search(query, **options):
        w["searches"].append((query, options))
        if w["error"]:
            raise w["error"]
        raw = load_fixture("exa_search_jobs.json")
        results = [to_result(r) for r in raw["results"]]
        results += [SearchResult(**r) for r in w["extra"]]
        return SearchOutcome(results=results, cost_dollars=raw["costDollars"]["total"])

    def reply(messages):
        w["prompts"].append(messages[1].content)
        return w["replies"].get("SearchRoleList")

    monkeypatch.setattr(search.exa_search, "search", fake_search)
    monkeypatch.setattr(
        llm, "get_llm", fake_llm({"SearchRoleList": reply}, w["llm_calls"], [])
    )
    return w


def test_agency_rule_reads_domains_and_wording() -> None:
    assert search.agency_rule(HAYS, "Head of Finance") == "posted on hays.co.uk"
    said = search.agency_rule(OTHER, "Our client, a London fintech, is hiring")
    assert said == 'says "our client"'
    assert search.agency_rule(GC, "Monzo is hiring a Data Director") is None


async def test_search_excludes_own_ats_and_blocked_sites(world) -> None:
    world["replies"]["SearchRoleList"] = SearchRoleList(roles=[])
    await search.search_roles(company(), [DOMAIN], NOW)
    [(query, options)] = world["searches"]
    assert query.startswith("Job advert at Monzo (")
    # No publish-date filter: Exa drops undated pages (25 Nov review).
    assert "start_published" not in options
    excluded = options["exclude_domains"]
    assert {"linkedin.com", DOMAIN, "greenhouse.io", "ashbyhq.com"} <= set(excluded)
    # Exa's people library took result slots with profiles of real people.
    assert "exa.ai" in excluded


async def test_keeps_quoted_single_adverts_as_unverified(world) -> None:
    world["replies"]["SearchRoleList"] = SearchRoleList(
        roles=[
            role(GC, "Data Director, Growth and Marketing", "Data Director, Growth"),
            role(TAX, "Senior Director of Global Tax", "Senior Director of Global Tax"),
        ]
    )
    found = await search.search_roles(company(), [DOMAIN], NOW)
    assert found["complete"]
    first, second = found["jobs"]
    assert first["source"] == "search"
    assert first["source_job_id"] == search.page_key(GC)
    assert (
        first["url"] == GC and first["title"] == "Data Director, Growth and Marketing"
    )
    # These results have no date, so nothing says they are recent.
    assert first["status"] == "unverified" and first["posted_at"] is None
    assert first["is_agency_ad"] is False
    assert second["title"] == "Senior Director of Global Tax"
    assert len(first["description_extract"]) <= 500


async def test_invented_quotes_and_unknown_urls_are_dropped(world) -> None:
    world["replies"]["SearchRoleList"] = SearchRoleList(
        roles=[
            role(GC, "Chief Data Officer", "Chief Data Officer"),
            role("https://made-up.example.com/job", "Head of Tax", "Head of Tax"),
            role(GC, "Data Director", "Data Director, Growth"),
            role(f"{GC}/", "Data Director again", "Data Director, Growth"),
        ]
    )
    found = await search.search_roles(company(), [DOMAIN], NOW)
    reasons = [d["reason"] for d in found["report"]["dropped"]]
    assert reasons == ["quote_not_found", "unknown_source"]
    # The same advert twice (with a trailing slash) is one role.
    assert [j["title"] for j in found["jobs"]] == ["Data Director"]
    assert found["counts"]["search_dropped"] == 2


async def test_agency_adverts_flagged_by_rule_then_llm(world) -> None:
    world["extra"] = [
        {
            "title": "Head of Finance - Monzo partner fintech",
            "url": HAYS,
            "content": "Head of Finance for a Monzo-backed fintech in London.",
        },
        {
            "title": "Head of Data at Monzo",
            "url": OTHER,
            "content": "Monzo needs a Head of Data. Apply via our partner.",
        },
    ]
    world["replies"]["SearchRoleList"] = SearchRoleList(
        roles=[
            role(HAYS, "Head of Finance", "Head of Finance", "employer"),
            role(OTHER, "Head of Data", "Head of Data", "agency"),
            role(GC, "Data Director", "Data Director, Growth", "employer"),
        ]
    )
    found = await search.search_roles(company(), [DOMAIN], NOW)
    flags = {j["title"]: j["is_agency_ad"] for j in found["jobs"]}
    # The rule beats the LLM's "employer"; the LLM decides when the rule can't.
    assert flags == {
        "Head of Finance": True,
        "Head of Data": True,
        "Data Director": False,
    }
    assert found["counts"]["agency_ads"] == 2
    kept = {k["title"]: k["agency"] for k in found["report"]["kept"]}
    assert kept["Head of Finance"] == "posted on hays.co.uk"
    assert kept["Head of Data"] == "llm says agency"


async def test_dated_recent_results_are_possibly_live(world) -> None:
    world["extra"] = [
        {
            "title": "Head of Risk at Monzo",
            "url": OTHER,
            "content": "Monzo is hiring a Head of Risk.",
            "published_date": "2026-11-01",
        }
    ]
    world["replies"]["SearchRoleList"] = SearchRoleList(
        roles=[role(OTHER, "Head of Risk", "Head of Risk")]
    )
    [found_job] = (await search.search_roles(company(), [DOMAIN], NOW))["jobs"]
    assert found_job["status"] == "possibly_live"
    assert search.status_for(datetime(2026, 9, 1, tzinfo=UTC), NOW) == "unverified"


async def test_results_not_naming_the_company_are_skipped(world) -> None:
    world["extra"] = [
        {"title": "Head of Data", "url": OTHER, "content": "Acme is hiring."}
    ]
    world["replies"]["SearchRoleList"] = SearchRoleList(roles=[])
    found = await search.search_roles(company(), [DOMAIN], NOW)
    assert found["report"]["skipped"]["other_company"] == 1
    assert OTHER not in world["prompts"][0]


async def test_failed_search_or_reply_is_incomplete(world) -> None:
    world["error"] = httpx.ConnectError("down")
    failed = await search.search_roles(company(), [DOMAIN], NOW)
    assert not failed["complete"] and failed["counts"]["search_failures"] == 1
    assert world["llm_calls"] == []
    world["error"] = None
    world["replies"]["SearchRoleList"] = None
    no_reply = await search.search_roles(company(), [DOMAIN], NOW)
    assert not no_reply["complete"] and no_reply["jobs"] == []


async def test_spent_budget_skips_the_role_search(world) -> None:
    spent = {"cap": 0.0, "spent": 0.0, "searches": 0, "skipped": 0, "reported": True}
    found = await search.search_roles(company(), [DOMAIN], NOW, spent)
    assert world["searches"] == []
    assert found["complete"] is False
    assert spent["skipped"] == 1


async def test_role_searches_are_charged(world) -> None:
    world["replies"]["SearchRoleList"] = SearchRoleList(roles=[])
    budget = {"cap": 1.0, "spent": 0.0, "searches": 0, "skipped": 0, "reported": True}
    await search.search_roles(company(), [DOMAIN], NOW, budget)
    assert budget["searches"] == 1 and budget["spent"] == 0.007


def test_query_names_the_projects_target_roles() -> None:
    # A generic query missed Sunsave's Finance Director (25 Nov review).
    roles = ["Finance Director", "CFO", "COO"]
    assert search.query(company(), roles) == (
        "Job advert at Monzo (monzo.com) for a Finance Director, CFO or COO role, "
        "with a job description and how to apply"
    )
    assert "for a CFO role," in search.query(company(), ["CFO"])
    assert "senior director, head of or lead role" in search.query(company(), [])
    many = [f"Role {n}" for n in range(12)]
    assert "Role 7 role" in search.query(company(), many)
    assert "Role 8" not in search.query(company(), many)


async def test_target_roles_reach_the_search(world) -> None:
    world["replies"]["SearchRoleList"] = SearchRoleList(roles=[])
    await search.search_roles(company(), [DOMAIN], NOW, None, ["Finance Director"])
    [(query, _)] = world["searches"]
    assert "for a Finance Director role" in query


async def test_old_and_closed_adverts_are_dropped_undated_kept(world) -> None:
    extra = "https://jobs.example.com/monzo-"
    world["extra"] = [
        {
            "title": "Finance Director at Monzo",
            "url": extra + "old",
            "content": "Monzo is hiring a Finance Director.",
            "published_date": "2026-08-01T00:00:00Z",
        },
        {
            "title": "Strategic Finance Lead at Monzo",
            "url": extra + "paused",
            "content": "Applications are temporarily paused for this Monzo role.",
            "published_date": "2026-11-01T00:00:00Z",
        },
        {
            "title": "Finance Director at Monzo",
            "url": extra + "undated",
            "content": "Monzo is hiring a Finance Director in London.",
            "published_date": None,
        },
    ]
    world["replies"]["SearchRoleList"] = SearchRoleList(roles=[])
    found = await search.search_roles(company(), [DOMAIN], NOW)
    skipped = found["report"]["skipped"]
    assert skipped["too_old"] == 1 and skipped["closed"] == 1
    [prompt] = world["prompts"]
    assert extra + "undated" in prompt
    assert extra + "old" not in prompt and extra + "paused" not in prompt
