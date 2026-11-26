from app.features.companies.discovery import plan
from app.features.companies.discovery.shapes import ExaPlan, PlannedCriterion
from app.integrations import llm
from tests.fake_llm import fake_llm

CRITERIA = {"description": "UK healthtech scale-ups", "funding_stages": ["Series A"]}


def criterion(text: str, checks: str = "other") -> PlannedCriterion:
    return PlannedCriterion(description=text, checks=checks)


async def test_compile_plan_trims_to_five(monkeypatch) -> None:
    reply = ExaPlan(
        query=" UK healthtech ",
        criteria=[criterion(f"rule {i}", "hq") for i in range(7)] + [criterion(" ")],
    )
    calls: list[str] = []
    names: list[str] = []
    monkeypatch.setattr(llm, "get_llm", fake_llm({"ExaPlan": reply}, calls, names))

    result, usage = await plan.compile_plan(CRITERIA)

    assert result.query == "UK healthtech"
    assert [c.description for c in result.criteria] == [f"rule {i}" for i in range(5)]
    assert names == ["discovery_plan.llm"]
    assert usage["llm_calls"] == 1
    assert "plan_fallback" not in usage


async def test_bad_reply_falls_back_to_the_description(monkeypatch) -> None:
    monkeypatch.setattr(llm, "get_llm", fake_llm({"ExaPlan": None}, [], []))
    result, usage = await plan.compile_plan(CRITERIA)
    assert result == ExaPlan(query="UK healthtech scale-ups", criteria=[])
    assert usage["plan_fallback"] == 1


def test_prompt_carries_the_recency_window() -> None:
    messages = plan.prompts.plan(CRITERIA, 3)
    assert "last 3 years" in messages[0].content
    assert "Series A" in messages[1].content


def test_search_body() -> None:
    planned = ExaPlan(query="q", criteria=[criterion("c", "hq")])
    body = plan.search_body(planned, 30, [{"source": "import", "id": "import_1"}])
    assert body == {
        "query": "q",
        "count": 30,
        "entity": {"type": "company"},
        "criteria": [{"description": "c"}],
        "exclude": [{"source": "import", "id": "import_1"}],
    }
    bare = plan.search_body(ExaPlan(query="q", criteria=[]), 5, [])
    assert "criteria" not in bare and "exclude" not in bare


def test_enrichments_use_options_for_stage_and_ownership() -> None:
    specs = {s["metadata"]["key"]: s for s in plan.enrichment_specs()}
    assert specs["funding_stage"]["format"] == "options"
    assert specs["ownership"]["format"] == "options"
    assert {"Private equity backed", "Public"} <= {
        o["label"] for o in specs["funding_stage"]["options"]
    }
    assert len(specs) == 8


def test_plan_sees_company_criteria_only() -> None:
    criteria = {
        **CRITERIA,
        "regions": ["London"],
        "target_roles": ["CFO"],
        "seniority_levels": ["director"],
        "workplace_models": ["hybrid"],
        "exclude_role_keywords": ["Chief of Staff"],
    }
    system, human = plan.prompts.plan(criteria, 3)
    assert "CFO" not in human.content
    assert "hybrid" not in human.content
    assert "Chief of Staff" not in human.content
    assert "London" in human.content
    assert "Never write rules about job roles" in system.content


def test_firmographic_enrichments_ask_for_sources_other_than_linkedin() -> None:
    specs = {s["metadata"]["key"]: s for s in plan.enrichment_specs()}
    for key in ("employees", "hq_city", "hq_country", "operating_countries"):
        assert "not from LinkedIn" in specs[key]["description"]
    assert "LinkedIn" not in specs["funding_stage"]["description"]


def test_prompt_keeps_rules_to_listed_fields() -> None:
    # 26e live checks: "growing fast" in the description became a growth rule
    # (or part of the size rule) and "United Kingdom, London" an HQ rule for
    # London only, and Exa found 1 company of 10.
    system = plan.prompts.plan(CRITERIA, 3)[0].content
    assert "The description shapes the query only" in system
    assert "never growth" in system
    assert "One subject per rule" in system
    assert "Locations are alternatives" in system
    assert "never narrows to a city" in system


def test_growth_reaches_the_plan_only_when_listed() -> None:
    described = {**CRITERIA, "description": "UK fintech scale-ups growing fast"}
    human = plan.prompts.plan(described, 3)[1].content
    assert "Growth signals" not in human
    listed = {**described, "growth_signals": ["Headcount up 50% in a year"]}
    human = plan.prompts.plan(listed, 3)[1].content
    assert "Growth signals: Headcount up 50% in a year" in human


def test_rules_with_no_listed_field_are_dropped() -> None:
    compiled = ExaPlan(
        query="UK fintech scale-ups growing fast",
        criteria=[
            criterion("HQ in the United Kingdom", "hq"),
            criterion("Has between 100 and 1,000 employees", "size"),
            criterion("Shows rapid growth", "other"),
            criterion("Is independent, not a subsidiary", "ownership"),
        ],
    )
    kept, dropped = plan.drop_unlisted(compiled, CRITERIA)
    # The independence rule stays: it is implied for scale-ups (26b design).
    assert [c.checks for c in kept.criteria] == ["hq", "size", "ownership"]
    assert dropped == 1

    listed = {**CRITERIA, "growth_signals": ["Headcount up"]}
    kept, dropped = plan.drop_unlisted(compiled, listed)
    assert len(kept.criteria) == 4 and dropped == 0


async def test_compile_plan_reports_dropped_rules(monkeypatch) -> None:
    reply = ExaPlan(
        query="UK healthtech",
        criteria=[criterion("HQ in the UK", "hq"), criterion("Growing fast")],
    )
    monkeypatch.setattr(llm, "get_llm", fake_llm({"ExaPlan": reply}, [], []))
    result, usage = await plan.compile_plan(CRITERIA)
    assert [c.description for c in result.criteria] == ["HQ in the UK"]
    assert usage["plan_rules_dropped"] == 1


def test_prompt_example_names_no_sector() -> None:
    # The old example ("not a pharma company") was copied into every plan.
    assert "pharma" not in plan.prompts.plan(CRITERIA, 3)[0].content


def test_unasked_exclusion_clauses_are_stripped() -> None:
    compiled = ExaPlan(
        query="UK climate tech",
        criteria=[
            criterion(
                "Company operates in climate technology, and is not primarily "
                "a pharmaceutical company.",
                "sector",
            ),
            criterion("Company has between 50 and 500 employees.", "size"),
            criterion(
                "Company is VC-backed and is not a subsidiary of another company.",
                "ownership",
            ),
        ],
    )
    kept, stripped = plan.strip_unasked_exclusions(compiled, CRITERIA)
    # The ownership rule keeps its "not a subsidiary": that is its subject.
    assert [c.description for c in kept.criteria] == [
        "Company operates in climate technology.",
        "Company has between 50 and 500 employees.",
        "Company is VC-backed and is not a subsidiary of another company.",
    ]
    assert stripped == 1

    asked = {**CRITERIA, "exclude_keywords": ["pharmaceutical"]}
    kept, stripped = plan.strip_unasked_exclusions(compiled, asked)
    assert kept == compiled and stripped == 0


async def test_compile_plan_reports_stripped_exclusions(monkeypatch) -> None:
    reply = ExaPlan(
        query="UK healthtech",
        criteria=[criterion("Company is in healthtech and is not a bank.", "sector")],
    )
    monkeypatch.setattr(llm, "get_llm", fake_llm({"ExaPlan": reply}, [], []))
    result, usage = await plan.compile_plan(CRITERIA)
    assert [c.description for c in result.criteria] == ["Company is in healthtech."]
    assert usage["plan_exclusions_stripped"] == 1
