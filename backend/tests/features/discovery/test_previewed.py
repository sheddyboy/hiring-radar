"""A discovery run started from a preview sends Exa that preview's plan."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.features.companies.discovery import handler, previewed
from app.features.companies.discovery.shapes import ExaPlan, PlannedCriterion
from app.features.projects.schemas import ProjectCriteria
from tests.features.discovery.conftest import WEBSET_ID

PREVIEWED = ExaPlan(
    query="Previewed: UK healthtech scale-ups",
    criteria=[
        PlannedCriterion(
            description="Company's headquarters is in the United Kingdom",
            checks="hq",
        ),
        PlannedCriterion(description="Company has 50 to 500 employees", checks="size"),
    ],
)


def save(world, run_row, **changes) -> str:
    # A saved preview of the run's project, as the preview route stores it.
    criteria = ProjectCriteria.model_validate(world["project"]["criteria"]).model_dump()
    row = {
        "id": uuid4(),
        "org_id": run_row["org_id"],
        "project_id": run_row["project_id"],
        "criteria": previewed.snapshot(criteria),
        "plan": PREVIEWED.model_dump(),
        "created_at": datetime.now(UTC) - timedelta(minutes=5),
        **changes,
    }
    world["previews"][row["id"]] = row
    run_row["payload"] = {"target": 10, "preview_id": str(row["id"])}
    return str(row["id"])


def search_body(world) -> dict:
    (search,) = [
        r
        for r in world["requests"]
        if r.method == "POST" and r.url.path.endswith("/searches")
    ]
    return json.loads(search.content)


@pytest.fixture(autouse=True)
def existing_webset(world) -> None:
    world["project"]["exa_webset_id"] = WEBSET_ID


async def test_run_sends_the_previewed_plan(world, run_row) -> None:
    save(world, run_row)
    stats = await handler.run(None, run_row)

    body = search_body(world)
    assert body["query"] == PREVIEWED.query
    assert [c["description"] for c in body["criteria"]] == [
        c.description for c in PREVIEWED.criteria
    ]
    assert stats["plan_source"] == "preview"
    assert "preview_stale" not in stats
    assert stats["exa_criteria"] == [c.description for c in PREVIEWED.criteria]
    # No plan call: only fit scoring reaches the LLM.
    assert "discovery_plan.llm" not in world["llm_names"]


@pytest.mark.parametrize(
    ("changes", "edit", "reason"),
    [
        ({}, True, "criteria_changed"),
        ({"created_at": datetime.now(UTC) - timedelta(hours=25)}, False, "expired"),
        ({"project_id": uuid4()}, False, "not_found"),
        ({"org_id": uuid4()}, False, "not_found"),
    ],
)
async def test_stale_preview_compiles_a_new_plan(
    world, run_row, changes, edit, reason
) -> None:
    save(world, run_row, **changes)
    if edit:
        world["project"]["criteria"]["locations"] = ["UK", "Ireland"]
    stats = await handler.run(None, run_row)

    assert search_body(world)["query"] == "UK healthtech scale-ups"
    assert stats["plan_source"] == "compiled"
    assert stats["preview_stale"] == reason
    assert world["llm_names"][0] == "discovery_plan.llm"


async def test_unknown_preview_id_compiles_a_new_plan(world, run_row) -> None:
    run_row["payload"] = {"preview_id": "not-a-uuid"}
    stats = await handler.run(None, run_row)

    assert (stats["plan_source"], stats["preview_stale"]) == ("compiled", "not_found")


async def test_role_fields_do_not_make_a_preview_stale(world, run_row) -> None:
    # Roles never reach Exa (prompts.ROLE_FIELDS), so editing them keeps the plan.
    save(world, run_row)
    world["project"]["criteria"]["target_roles"] = ["CFO"]
    stats = await handler.run(None, run_row)

    assert stats["plan_source"] == "preview"


async def test_run_without_a_preview_compiles(world, run_row) -> None:
    stats = await handler.run(None, run_row)

    assert stats["plan_source"] == "compiled"
    assert "preview_stale" not in stats
