"""Slice 27c: Exa Websets, company sites and the discovery LLM nodes replayed
from data.json, so discovery, its preview and enrichment run in the demo."""

import pytest

from app.config import get_settings
from app.features.companies.discovery import plan as planning
from app.features.companies.discovery.shapes import ExaPlan, FitScoreList
from app.features.companies.enrichment import prompts as enrich_prompts
from app.features.companies.enrichment.facts import quoted_source
from app.features.companies.enrichment.shapes import EnrichmentFacts
from app.features.companies.website import fetch_page, find_site_facts, page_text
from app.features.demo import replay_llm, replay_websets
from app.features.demo.build import build_rows, load_data
from app.features.demo.replay_http import replay_client
from app.integrations import http
from app.integrations.exa import imports, websets

FINTECH = {
    "description": "UK fintech scale-ups likely to hire a CFO",
    "sectors": ["Fintech", "Payments", "Lending"],
    "locations": ["UK"],
    "company_sizes": ["50-500"],
    "funding_stages": ["Series A", "Series B", "Series C"],
}


@pytest.fixture
def replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    monkeypatch.setattr(get_settings(), "demo_poll_seconds", 0)
    client = replay_client()
    monkeypatch.setattr(http, "get_http_client", lambda: client)
    replay_websets.reset()


def plan_for(criteria: dict) -> ExaPlan:
    from app.features.companies.discovery import prompts

    messages = prompts.plan(criteria, 3)
    reply, _ = replay_llm.reply("discovery_plan", ExaPlan, messages)
    assert reply is not None
    return reply


def test_replayed_plan_has_one_tagged_rule_per_field() -> None:
    plan = plan_for(FINTECH)
    assert plan.query == FINTECH["description"]
    assert [c.checks for c in plan.criteria] == ["hq", "sector", "size", "funding"]
    assert "the United Kingdom" in plan.criteria[0].description
    assert "between 50 and 500 employees" in plan.criteria[2].description


@pytest.mark.usefixtures("replay")
async def test_a_search_finds_companies_over_a_few_polls() -> None:
    plan = plan_for(FINTECH)
    body = planning.search_body(plan, 10, [])
    created = await websets.create_webset(
        {"externalId": "p1", "search": body, "enrichments": planning.enrichment_specs()}
    )
    search_id = created["searches"][0]["id"]
    seen: list[int] = []

    async def on_progress(search: dict) -> None:
        seen.append(search["progress"]["found"])

    done = await websets.wait_for_search(created["id"], search_id, on_progress)
    assert done["search"]["status"] == "completed"
    assert done["webset"]["status"] == "idle"
    assert seen[0] == 0 and seen[-1] == 10 and seen == sorted(seen)
    items = await websets.list_items(created["id"], search_id)
    names = {i["properties"]["company"]["name"] for i in items}
    # Discover-only companies are found beside seeded ones.
    assert {"Kestrel Ledger", "Copperleaf Credit", "Thistledown Pay"} <= names
    assert "Northwind Pay" in names
    # A US headquarters and a Series D fail the criteria, as Exa would say.
    assert "Ridgewell Pay" not in names
    assert "Corvid Payments" not in names
    assert not any(
        "health" in i["properties"]["company"]["industry"].lower() for i in items
    )
    item = next(
        i for i in items if i["properties"]["company"]["name"] == "Thistledown Pay"
    )
    assert len(item["evaluations"]) == len(plan.criteria)
    stage = next(e for e in item["enrichments"] if e["enrichmentId"].endswith("-enr-0"))
    # Thistledown Pay's enrichment contradicts the criterion it passed.
    assert stage["result"] == ["Series D"]


@pytest.mark.usefixtures("replay")
async def test_an_appended_search_skips_excluded_and_earlier_finds() -> None:
    plan = plan_for(FINTECH)
    imported = await imports.create_csv_import(
        [{"name": "Kestrel Ledger", "url": "https://kestrelledger.example"}], "exclude"
    )
    body = planning.search_body(plan, 3, [{"source": "import", "id": imported["id"]}])
    created = await websets.create_webset(
        {"externalId": "p2", "search": body, "enrichments": planning.enrichment_specs()}
    )
    first = created["searches"][0]["id"]
    await websets.wait_for_search(created["id"], first)
    found = {
        i["properties"]["url"] for i in await websets.list_items(created["id"], first)
    }
    assert "https://kestrelledger.example/" not in found
    second = await websets.create_search(created["id"], {**body, "behavior": "append"})
    await websets.wait_for_search(created["id"], second["id"])
    again = {
        i["properties"]["url"]
        for i in await websets.list_items(created["id"], second["id"])
    }
    assert again and not again & found


@pytest.mark.usefixtures("replay")
async def test_preview_returns_samples_for_the_query() -> None:
    body = await websets.preview({"query": "UK digital health companies", "count": 10})
    names = {i["properties"]["company"]["name"] for i in body["items"]}
    assert "Carebridge Health" in names and "Northwind Pay" not in names
    assert body["search"]["criteria"]


@pytest.mark.usefixtures("replay")
async def test_company_sites_load_and_link_their_board() -> None:
    site = await find_site_facts("kestrelledger.example", need_number=False)
    assert site is not None
    assert site["home"]["url"].startswith("https://kestrelledger.example")
    careers = await fetch_page("https://kestrelledger.example/careers")
    assert careers and "boards.greenhouse.io/kestrel" in careers["html"]
    assert await fetch_page("https://kestrelledger.example/legal") is None
    assert await fetch_page("https://unknown.example/") is None


@pytest.mark.usefixtures("replay")
async def test_replayed_enrichment_quotes_the_company_pages() -> None:
    url = "https://heathfieldheat.example/about"
    page = await fetch_page(url)
    assert page is not None
    sources = {url: {"url": url, "type": "website", "text": page_text(page["html"])}}
    messages = enrich_prompts.enrich_company(
        "Heathfield Heat", "heathfieldheat.example", list(sources.values())
    )
    facts, _ = replay_llm.reply("enrich_company", EnrichmentFacts, messages)
    assert facts is not None and facts.funding and facts.headcount
    assert facts.funding.stage == "Series A"
    assert facts.headcount.employees == 320
    assert facts.sector and facts.sector.label == "Clean tech"
    for fact in (facts.funding, facts.headcount, facts.sector, *facts.geographies):
        assert quoted_source(fact.source_url, fact.quote, sources)[1] is None


def test_replayed_fit_scores_link_only_listed_evidence() -> None:
    from app.features.companies.discovery import prompts

    candidate = {
        "domain": "copperleafcredit.example",
        "name": "Copperleaf Credit",
        "description": "",
        "verdicts": [],
        "facts": {},
        "flags": [],
        "evidence": [{"source_url": "https://copperleafcredit.example/about"}],
    }
    messages = prompts.score_fit(FINTECH, [candidate])
    scores, _ = replay_llm.reply("score_fit", FitScoreList, messages)
    assert scores is not None
    (score,) = scores.scores
    assert 50 <= score.score <= 100
    assert score.reasons[0].evidence_url == "https://copperleafcredit.example/about"


def test_the_seed_never_inserts_discover_only_companies() -> None:
    from datetime import UTC, datetime
    from uuid import uuid4

    rows = build_rows(load_data(), uuid4(), uuid4(), datetime.now(UTC))
    seeded = {c["domain"] for c in rows["companies"]}
    found_only = {c["domain"] for c in load_data()["discoverable"]}
    assert found_only and not seeded & found_only


def test_discover_only_companies_clash_with_nothing_seeded() -> None:
    # A clash would make the "new" company an exclusion or a seeded one.
    data = load_data()
    taken = {c["domain"] for c in data["companies"]}
    taken |= {e["value"] for e in data["exclusions"] if e["kind"] == "domain"}
    names = {c["name"] for c in data["companies"]}
    names |= {e["value"] for e in data["exclusions"] if e["kind"] == "company"}
    for c in data["discoverable"]:
        assert c["domain"] not in taken and c["name"] not in names
        assert c["domain"].endswith(".example") and "links" not in c


@pytest.mark.usefixtures("replay")
async def test_a_webset_lost_on_restart_comes_back_with_enrichments() -> None:
    plan = plan_for(FINTECH)
    body = planning.search_body(plan, 2, [])
    search = await websets.create_search("demo-ws-lost", {**body, "behavior": "append"})
    await websets.wait_for_search("demo-ws-lost", search["id"])
    items = await websets.list_items("demo-ws-lost", search["id"])
    assert items and all(i["enrichments"] for i in items)


@pytest.mark.usefixtures("replay")
async def test_found_companies_boards_pass_refresh_checks() -> None:
    # Refresh reads a found company's careers page, checks the board it links
    # and lists its roles, as it does for a real company.
    from app.features.vacancies.sources import SOURCES
    from app.features.vacancies.sources.detect import detect_boards
    from app.features.vacancies.sources.probe import linked_board_ok

    for c in load_data()["discoverable"]:
        if not c["ats"]:
            continue
        boards = await detect_boards(f"https://{c['domain']}/careers")
        assert boards, c["key"]
        provider, board = boards[0]
        assert provider == c["ats"]
        assert await linked_board_ok(provider, board, c["domain"], c["name"])
        jobs = await SOURCES[provider](board)
        assert {j["title"] for j in jobs} == {v["title"] for v in c["vacancies"]}
