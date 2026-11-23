import json
from uuid import uuid4

import pytest

from app.config import get_settings
from app.features.companies.discovery import handler
from tests.features.discovery.conftest import SEARCH_ID, WEBSET, WEBSET_ID


def posts(world, suffix: str) -> list:
    return [
        r
        for r in world["requests"]
        if r.method == "POST" and r.url.path.endswith(suffix)
    ]


def by_name(world) -> dict:
    return {c["name"]: c for c in world["companies"].values()}


async def test_first_run_creates_the_webset_and_saves(world, run_row) -> None:
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "completed"
    assert stats["items"] == 12
    assert stats["saved"] == 12
    assert stats["exa_cost_dollars"] == pytest.approx(1.126)
    assert stats["exa_cost_source"] == "exa"
    assert stats["exa_found"] == 27
    assert stats["count"] == 30
    assert stats["exa_search_id"] == SEARCH_ID
    assert stats["exa_dashboard_url"].endswith(WEBSET_ID)
    assert world["project"]["exa_webset_id"] == WEBSET_ID
    (create,) = posts(world, "/websets/v0/websets")
    body = json.loads(create.content)
    assert body["externalId"] == str(run_row["project_id"])
    assert body["search"]["count"] == 30
    assert len(body["search"]["criteria"]) == 5
    assert len(body["enrichments"]) == 8
    assert world["finished"][0]["cost_dollars"] == pytest.approx(1.126)
    # Exa's split is kept beside the counts, for refitting the estimates.
    assert world["finished"][0]["units"] == {
        "found": 27,
        "analyzed": WEBSET["searches"][0]["progress"]["analyzed"],
        "cost_agent_compute": 0.626,
        "cost_search": 0.5,
    }
    assert world["queued_runs"][0][0] == "enrich"
    assert world["llm_names"] == [
        "discovery_plan.llm",
        "score_fit.llm",
        "score_fit.llm",
    ]


async def test_facts_are_saved_with_sources(world, run_row) -> None:
    await handler.run(None, run_row)

    numan = by_name(world)["Numan"]
    assert numan["funding_stage"] == "Series B"
    assert numan["size_band"] == "201-500 employees"
    assert numan["website"] == "https://numan.com/"
    assert world["sources"][numan["id"]]["funding_stage"].startswith("https://")
    link = world["links"][numan["id"]]
    assert link["review_flags"] == []
    assert link["exa_item_id"].startswith("witem_")


async def test_conflicts_are_flagged_and_left_blank(world, run_row) -> None:
    stats = await handler.run(None, run_row)

    hexarad = by_name(world)["Hexarad"]
    assert "funding_stage" not in hexarad
    flags = world["links"][hexarad["id"]]["review_flags"]
    assert [f["code"] for f in flags] == ["funding_stage_conflict"]
    micrima = by_name(world)["Micrima Limited"]
    assert "hq_location" not in micrima
    assert stats["flagged"] >= 4


async def test_linkedin_only_facts_are_not_saved(world, run_row) -> None:
    await handler.run(None, run_row)
    lilli = by_name(world)["Lilli"]
    assert "funding_stage" not in lilli
    assert "size_band" not in lilli
    assert all("linkedin.com" not in e["source_url"] for e in world["evidence"])


async def test_keyword_and_exclusion_gates(world, run_row) -> None:
    world["project"]["criteria"]["exclude_keywords"] = ["imaging"]
    world["exclusions"] = [{"kind": "domain", "value": "numan.com"}]
    stats = await handler.run(None, run_row)

    assert stats["dropped_keyword"] >= 1
    assert stats["dropped_excluded"] == 1
    assert "Qureight" not in by_name(world)
    assert "Numan" not in by_name(world)
    # The exclusion also went to Exa as an import.
    upload = next(r for r in world["requests"] if r.method == "PUT")
    assert b"https://numan.com" in upload.content
    assert json.loads(posts(world, "/websets/v0/websets")[0].content)["search"][
        "exclude"
    ] == [{"source": "import", "id": "import_test_01"}]


async def test_redirect_becomes_the_domain_and_an_alias(world, run_row) -> None:
    world["redirects"] = {"semble.io": "semble.health"}
    await handler.run(None, run_row)

    assert "semble.health" in world["companies"]
    assert "semble.io" not in world["companies"]
    assert ("semble.io", "redirect") in world["aliases"]


async def test_same_name_on_another_domain_flags_the_existing_company(
    world, run_row
) -> None:
    existing = {"id": uuid4(), "name": "Semble Ltd", "domain": "semble.co.uk"}
    world["project_companies"] = [existing]
    stats = await handler.run(None, run_row)

    assert stats["dropped_possible_duplicate"] == 1
    ((company_id, flags),) = world["flags_added"]
    assert company_id == existing["id"]
    assert flags[0]["code"] == "possible_duplicate"
    assert flags[0]["values"]["other_domain"] == "semble.io"


async def test_already_in_project_is_skipped(world, run_row) -> None:
    company = {"id": uuid4(), "name": "Numan", "domain": "numan.com"}
    world["companies"]["numan.com"] = company
    world["links"][company["id"]] = {"status": "monitoring"}
    stats = await handler.run(None, run_row)
    assert stats["dropped_already_in_project"] == 1


async def test_site_that_does_not_load_is_dropped(world, run_row) -> None:
    world["no_site"] = {"numan.com", "doccla.com"}
    stats = await handler.run(None, run_row)
    assert stats["dropped_site_not_loading"] == 1


async def test_monthly_budget_stops_before_exa(world, run_row) -> None:
    world["month_spend"] = 15.0
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "monthly_budget"
    assert world["requests"] == []
    assert world["llm_calls"] == []
    assert "monthly budget reached" in world["events"][-1]


async def test_count_is_capped_by_the_run_budget(world, run_row, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "exa_run_budget_dollars", 1.0)
    stats = await handler.run(None, run_row)
    assert stats["count"] == 14
    assert stats["count_capped_by"] == "run_budget"


async def test_search_is_stopped_at_the_run_cap(world, run_row, monkeypatch) -> None:
    # The running fixture (900 analysed, 5 found) estimates at $0.53.
    monkeypatch.setattr(get_settings(), "exa_run_budget_dollars", 0.5)
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "run_budget"
    assert stats["exa_cap_dollars"] == 0.5
    assert posts(world, "/cancel")
    assert any(
        e.startswith("Stopped the Exa search at the $0.50 run cap")
        for e in world["events"]
    )
    # What it found before the stop is still checked and saved.
    assert stats["saved"] == 12


async def test_search_is_stopped_at_what_is_left_of_the_month(world, run_row) -> None:
    world["month_spend"] = 14.6
    stats = await handler.run(None, run_row)
    assert stats["stop_reason"] == "monthly_budget"
    assert any("$0.40 monthly cap" in e for e in world["events"])


async def test_org_cap_stops_before_exa(world, run_row) -> None:
    # An admin's $5 cap, not the $15 default.
    world["monthly_cap"] = 5.0
    world["month_spend"] = 5.0
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "monthly_budget"
    assert world["requests"] == []
    assert world["events"][-1] == "Exa monthly budget reached ($5.00 of $5.00)"


async def test_org_cap_stops_a_running_search(world, run_row) -> None:
    # $0.40 left of a $5 cap: the live stop uses the org's cap too.
    world["monthly_cap"] = 5.0
    world["month_spend"] = 4.6
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "monthly_budget"
    assert stats["exa_cap_dollars"] == 0.4
    assert posts(world, "/cancel")
    assert any("$0.40 monthly cap" in e for e in world["events"])


async def test_scheduled_run_asks_for_the_scheduled_count(
    world, run_row, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "exa_scheduled_count", 20)
    world["project"]["exa_webset_id"] = WEBSET_ID
    run_row["payload"] = {"scheduled": True}
    stats = await handler.run(None, run_row)

    assert stats["scheduled"] is True
    assert (stats["target"], stats["count"]) == (20, 20)
    (search,) = posts(world, "/searches")
    body = json.loads(search.content)
    assert (body["behavior"], body["count"]) == ("append", 20)


async def test_scheduled_run_never_asks_for_more_than_the_target(
    world, run_row
) -> None:
    world["project"]["target_volume"] = 8
    run_row["payload"] = {"scheduled": True}
    stats = await handler.run(None, run_row)
    assert stats["count"] == 8


async def test_progress_shows_the_running_cost(world, run_row) -> None:
    await handler.run(None, run_row)
    assert any(
        e.startswith("Exa found 5 of 30, 900 analysed, about $0.53 so far (cap $3.00)")
        for e in world["events"]
    )


async def test_later_runs_append_to_the_project_webset(world, run_row) -> None:
    world["project"]["exa_webset_id"] = WEBSET_ID
    await handler.run(None, run_row)

    assert posts(world, "/websets/v0/websets") == []
    (search,) = posts(world, "/searches")
    assert json.loads(search.content)["behavior"] == "append"


async def test_existing_webset_from_a_crash_is_reused(world, run_row) -> None:
    world["create_status"] = 409
    await handler.run(None, run_row)

    assert world["project"]["exa_webset_id"] == WEBSET_ID
    assert len(posts(world, "/searches")) == 1


async def test_rerun_resumes_its_search(world, run_row) -> None:
    world["run_call"] = {
        "id": uuid4(),
        "exa_id": SEARCH_ID,
        "cost_dollars": 1.5,
        "dashboard_url": None,
        "units": {"webset_id": WEBSET_ID, "checks": {}},
    }
    stats = await handler.run(None, run_row)

    assert stats["resumed"] is True
    assert stats["saved"] == 12
    assert [r for r in world["requests"] if r.method == "POST"] == []
    assert "discovery_plan.llm" not in world["llm_names"]


async def test_timeout_cancels_and_keeps_what_was_found(
    world, run_row, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "exa_max_wait_seconds", -1)
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "timeout"
    assert posts(world, "/cancel")
    # The wait lets enrichments finish after the cancel, so Exa's cost arrives.
    assert stats["exa_cost_source"] == "exa"


async def test_progress_events_name_found_companies(world, run_row) -> None:
    await handler.run(None, run_row)
    assert any(e.startswith("Searching Exa for 30 companies") for e in world["events"])
    assert any(e.startswith("Exa found 5 of 30") for e in world["events"])
    assert not any(e.startswith("Stopped") for e in world["events"])
    assert any(e == "Found Qureight (qureight.com)" for e in world["events"])
    assert world["events"][-1] == "Saved 12 companies"


async def test_item_spans_explain_each_outcome(world, run_row, spans) -> None:
    world["project"]["criteria"]["exclude_keywords"] = ["imaging"]
    await handler.run(None, run_row)

    items = [s for s in spans.get_finished_spans() if s.name == "discovery.item"]
    assert len(items) == 12
    outputs = {
        s.attributes["company.domain"]: json.loads(s.attributes["output.value"])
        for s in items
    }
    assert outputs["qureight.com"]["outcome"] == "dropped:keyword"
    assert outputs["qureight.com"]["gates"]["keyword"] == "imaging"
    assert outputs["hexarad.com"]["flags"] == ["funding_stage_conflict"]
    assert outputs["intelligentlilli.com"]["facts"]["funding_stage"]["kept"] is False
    names = {s.name for s in spans.get_finished_spans()}
    assert {"discovery.plan", "discovery.score", "discovery.save"} <= names
    assert {"exa.webset.create", "exa.search.wait", "exa.items.list"} <= names
