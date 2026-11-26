"""A whole discovery run in demo replay (slice 27c): the real handler, gates,
scoring and save against replayed Exa, sites and LLM answers."""

import pytest

from app.config import get_settings
from app.features.companies import website
from app.features.companies.discovery import checks, handler
from app.features.demo import replay_websets
from app.features.demo.replay_http import replay_client
from app.integrations import http

FINTECH = {
    "description": "UK fintech scale-ups likely to hire a CFO",
    "sectors": ["Fintech", "Payments", "Lending"],
    "locations": ["UK"],
    "company_sizes": ["50-500"],
    "funding_stages": ["Series A", "Series B", "Series C"],
    "exclude_keywords": [],
}


@pytest.fixture
def replayed(world, monkeypatch: pytest.MonkeyPatch) -> dict:
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_mode", "replay")
    monkeypatch.setattr(settings, "demo_live_llm", False)
    monkeypatch.setattr(settings, "demo_poll_seconds", 0)
    client = replay_client()
    monkeypatch.setattr(http, "get_http_client", lambda: client)
    # The real site gate, reading the demo companies' replayed pages.
    monkeypatch.setattr(checks, "find_site_facts", website.find_site_facts)
    replay_websets.reset()
    world["project"]["criteria"].update(FINTECH)
    world["project"]["target_volume"] = 10
    return world


def by_name(world) -> dict:
    return {c["name"]: c for c in world["companies"].values()}


async def test_a_replayed_run_saves_flags_and_queues_enrichment(
    replayed, run_row
) -> None:
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "completed"
    assert stats["exa_cost_dollars"] == 0
    assert stats["items"] == 10
    assert stats["saved"] == 10
    saved = by_name(replayed)
    assert {"Kestrel Ledger", "Copperleaf Credit", "Thistledown Pay"} <= set(saved)
    assert "Ridgewell Pay" not in saved
    # Exa contradicts itself on Thistledown Pay's stage: flagged, left blank.
    thistledown = saved["Thistledown Pay"]
    assert "funding_stage" not in thistledown
    flags = replayed["links"][thistledown["id"]]["review_flags"]
    assert [f["code"] for f in flags] == ["funding_stage_conflict"]
    kestrel = saved["Kestrel Ledger"]
    assert kestrel["funding_stage"] == "Series B"
    assert kestrel["hq_location"] == "London, United Kingdom"
    assert kestrel["careers_url"] == "https://kestrelledger.example/careers"
    assert replayed["queued_runs"][0][0] == "enrich"
    progress = [e for e in replayed["events"] if "Found Kestrel Ledger" in str(e)]
    assert progress, "live progress names each company as it is found"
    # A replayed search costs nothing, so its progress shows no live estimate.
    found_lines = [e for e in replayed["events"] if str(e).startswith("Exa found")]
    assert found_lines and not any("$" in str(e) for e in found_lines)
