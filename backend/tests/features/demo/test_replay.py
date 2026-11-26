import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.config import get_settings
from app.features.demo import replay_llm
from app.features.demo.build import build_rows, load_data
from app.features.demo.limits import demo_refuses
from app.features.demo.replay_http import replay_client
from app.features.signals import prompts as signal_prompts
from app.features.signals.shapes import SignalList
from app.features.vacancies import prompts as vacancy_prompts
from app.features.vacancies.prompts import RoleScoreList
from app.features.vacancies.sources import SOURCES
from app.integrations import http, llm
from app.integrations.exa import agent, search
from app.integrations.exa.client import api_key
from app.integrations.http import get_http_client as real_get_http_client

# Seeded companies on each ATS (data.json keys double as board names).
BOARDS = {
    "greenhouse": "northwind",
    "ashby": "ledgerline",
    "lever": "brightvault",
    "workable": "quaypoint",
    "teamtailor": "fernbank",
}
COMPARED = ("source_job_id", "url", "title", "location", "workplace_model")


@pytest.fixture
def replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    client = replay_client()
    monkeypatch.setattr(http, "get_http_client", lambda: client)


@pytest.fixture(scope="module")
def seeded() -> dict[str, list[dict[str, Any]]]:
    return build_rows(load_data(), uuid4(), uuid4(), datetime.now(UTC))


def company_jobs(seeded: dict, key: str) -> dict[str, dict[str, Any]]:
    company = next(c for c in seeded["companies"] if c["ats_board"] == key)
    return {
        v["source_job_id"]: v
        for v in seeded["vacancies"]
        if v["company_id"] == company["id"]
        and v["source"] != "search"
        and v["status"] != "closed"
    }


@pytest.mark.usefixtures("replay")
@pytest.mark.parametrize("provider", list(BOARDS))
async def test_replayed_feed_lists_the_seeded_roles_unchanged(
    provider: str, seeded: dict
) -> None:
    # The property that keeps a replayed refresh from closing or "changing"
    # seeded roles: the real parser reads back exactly what the seed stored.
    board = BOARDS[provider]
    fetched = {j["source_job_id"]: j for j in await SOURCES[provider](board)}
    stored = company_jobs(seeded, board)
    if board == "northwind":
        # The replay closes one Northwind role and adds one.
        assert {j["title"] for j in fetched.values()} - {
            v["title"] for v in stored.values()
        } == {"Head of Treasury"}
        stored = {k: v for k, v in stored.items() if v["title"] != "VP Finance, Europe"}
        fetched = {k: v for k, v in fetched.items() if k in stored}
    assert set(fetched) == set(stored)
    for key, job in fetched.items():
        assert {f: job[f] for f in COMPARED} == {f: stored[key][f] for f in COMPARED}


@pytest.mark.usefixtures("replay")
async def test_unknown_requests_get_404_and_a_log_line(caplog) -> None:
    client = http.get_http_client()
    with caplog.at_level(logging.WARNING):
        response = await client.get("https://example.com/anything")
    assert response.status_code == 404
    assert "demo replay miss" in caplog.text
    board = await client.get("https://boards-api.greenhouse.io/v1/boards/nobody/jobs")
    assert board.status_code == 404


@pytest.mark.usefixtures("replay")
async def test_news_search_finds_the_company_and_costs_nothing() -> None:
    news = await search.search(
        "Brightvault (brightvault.example), a UK savings app", category="news"
    )
    assert [r.url for r in news.results] == [
        "https://northernbiz.example/brightvault-funding"
    ]
    assert news.cost_dollars == 0
    roles = await search.search('"Brightvault" jobs director')
    assert roles.results == []


@pytest.mark.usefixtures("replay")
async def test_research_runs_complete_with_a_recorded_or_fallback_note() -> None:
    created = await agent.create_run(
        {"query": "Research Gridspring (gridspring.example)."}
    )
    assert created["id"] == "demo-gridspring"
    done, timed_out = await agent.wait_for_run(created["id"])
    assert not timed_out
    assert done["status"] == "completed"
    assert done["output"]["structured"]["overview"].startswith("Gridspring")
    assert done["costDollars"]["total"] == 0
    other = await agent.get_run("demo-ledgerline")
    assert (
        "Demo mode has no recorded research"
        in other["output"]["structured"]["overview"]
    )


def test_replay_needs_no_exa_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "exa_api_key", None)
    with pytest.raises(RuntimeError):
        api_key()
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    assert api_key() == "demo"


def test_replay_mode_swaps_the_http_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    real_get_http_client.cache_clear()
    try:
        client = real_get_http_client()
        assert isinstance(client._transport, httpx.MockTransport)
    finally:
        real_get_http_client.cache_clear()


async def test_call_llm_replays_scores_without_openai(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")

    def no_openai(kind: str) -> None:
        raise AssertionError("OpenAI called in replay mode")

    monkeypatch.setattr(llm, "get_llm", no_openai)
    role = {
        "title": "Head of Treasury",
        "company_name": "Northwind Pay",
        "location": "London",
    }
    messages = vacancy_prompts.score_relevance(
        {"description": "UK fintech"}, [("R1", role)]
    )
    reply, usage = await llm.call_llm(
        "score_relevance", "smart", RoleScoreList, messages
    )
    assert reply is not None
    assert [(s.role, s.score) for s in reply.scores] == [("R1", 86)]
    assert usage["llm_calls"] == 1


async def test_call_llm_replays_signals_for_replayed_articles(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    article = {
        "url": "https://eurotech.example/tallyhawk-headcount_growth",
        "published_at": "2026-11-20",
        "text": "Tallyhawk (tallyhawk.example) plans to double its Berlin team.",
    }
    messages = signal_prompts.extract_signals(
        "Tallyhawk", "tallyhawk.example", [article], []
    )
    reply, _ = await llm.call_llm("extract_signals", "fast", SignalList, messages)
    assert reply is not None
    assert [(s.kind, s.source_url) for s in reply.signals] == [
        ("headcount_growth", article["url"])
    ]


def test_a_node_with_no_replay_skips(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        reply, usage = replay_llm.reply("no_such_node", RoleScoreList, [])
    assert reply is None
    assert usage["llm_calls"] == 1
    assert "demo replay miss" in caplog.text


def test_demo_refuses_only_unsupported_kinds_and_only_in_replay(monkeypatch) -> None:
    assert not demo_refuses("llm_demo")
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    assert demo_refuses("llm_demo")
    # Slice 27c: discovery and enrichment replay too.
    assert not demo_refuses("discovery") and not demo_refuses("enrich")
    assert not demo_refuses("refresh") and not demo_refuses("research")
