import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.signals import queries as signal_queries
from app.features.vacancies import queries, scoring
from app.features.vacancies.prompts import DimensionScore, RoleScore, RoleScoreList
from app.features.vacancies.schemas import DIMENSIONS
from app.integrations import llm
from tests.fake_llm import fake_llm

ORG = uuid4()
PROJECT = uuid4()
COMPANY = uuid4()
RUN = {"id": uuid4(), "org_id": ORG, "project_id": PROJECT}
CRITERIA = {
    "description": "UK fintech finance leaders",
    "seniority_levels": ["Director"],
}


def vacancy(title: str, **values: Any) -> dict[str, Any]:
    return {
        "id": uuid4(),
        "company_id": COMPANY,
        "company_name": "Acme",
        "title": title,
        "url": f"https://jobs.ashbyhq.com/acme/{uuid4()}",
        "location": "London",
        "workplace_model": None,
        "employment_type": None,
        "seniority": None,
        "description_extract": "Lead our finance team.",
        "posted_at": None,
        "status": "verified_live",
        "is_agency_ad": False,
        **values,
    }


def role_score(key: str, score: int, reasons: list[str], **parts: Any) -> RoleScore:
    # Every part scores 60 with a reason unless a test overrides it.
    dims = {
        name: DimensionScore(score=60, reason=f"{name} fits") for name in DIMENSIONS
    }
    return RoleScore(role=key, score=score, reasons=reasons, **(dims | parts))


class World:
    def __init__(self) -> None:
        self.candidates: list[dict] = []
        self.saved: dict[UUID, dict] = {}
        self.evidence: list[dict] = []
        self.llm_calls: list[str] = []
        self.prompts: list[list] = []
        self.score = 80
        self.signals: dict[UUID, list[dict]] = {}
        self.signals_asked: list[tuple] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def list_scoring_candidates(conn, org_id, project_id) -> list[dict]:
        assert (org_id, project_id) == (ORG, PROJECT)
        # Like the real query: roles already scored are not candidates again.
        return [v for v in w.candidates if v["id"] not in w.saved]

    async def upsert_project_vacancies(conn, org_id, project_id, rows) -> None:
        for row in rows:
            w.saved[row["vacancy_id"]] = row

    async def add_evidence(conn, org_id, company_id, items) -> int:
        w.evidence += items
        return len(items)

    async def emit_event(*args: Any) -> None:
        return None

    async def recent_signals(conn, org_id, company_ids) -> dict:
        w.signals_asked.append((org_id, sorted(set(company_ids))))
        return w.signals

    def reply(messages: list) -> RoleScoreList:
        w.prompts.append(messages)
        text = messages[-1].content
        keys = [
            line.split("]")[0][1:] for line in text.splitlines() if line[:2] == "[R"
        ]
        return RoleScoreList(
            scores=[role_score(k, w.score, ["Finance lead"]) for k in keys]
        )

    monkeypatch.setattr(queries, "list_scoring_candidates", list_scoring_candidates)
    monkeypatch.setattr(queries, "upsert_project_vacancies", upsert_project_vacancies)
    monkeypatch.setattr(company_queries, "add_evidence", add_evidence)
    monkeypatch.setattr(scoring, "emit_event", emit_event)
    monkeypatch.setattr(signal_queries, "recent_signals", recent_signals)
    monkeypatch.setattr(
        llm, "get_llm", fake_llm({"RoleScoreList": reply}, w.llm_calls, [])
    )
    return w


async def test_scores_passing_roles_with_url_reasons(world: World) -> None:
    cfo = vacancy("Chief Financial Officer")
    world.candidates = [cfo, vacancy("Finance Analyst")]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )

    assert counts["rule_filtered"] == 1
    assert counts["scored"] == 1
    assert counts["llm_calls"] == 1
    row = world.saved[cfo["id"]]
    assert row["relevance_score"] == 80
    assert row["score_reasons"] == [
        {"reason": "Finance lead", "evidence_url": cfo["url"]}
    ]
    assert [d["dimension"] for d in row["score_dimensions"]] == list(DIMENSIONS)
    assert row["score_dimensions"][0] == {
        "dimension": "sector",
        "score": 60,
        "reason": "sector fits",
    }
    # The system prompt asks for every part by its stored name.
    system = world.prompts[0][0].content
    assert all(f"- {name}:" in system for name in DIMENSIONS)
    # The prompt carries the role, never the filtered one.
    prompt = world.prompts[0][-1].content
    assert "Chief Financial Officer at Acme" in prompt
    assert "Finance Analyst" not in prompt
    # Relevant roles become company evidence linked to the vacancy.
    assert world.evidence[0]["vacancy_id"] == cfo["id"]
    assert world.evidence[0]["source_type"] == "ats"


async def test_rerun_makes_no_llm_calls(world: World) -> None:
    world.candidates = [vacancy("CFO")]
    project = {"id": PROJECT, "criteria": CRITERIA}
    await scoring.score_project(None, RUN, project)

    counts = await scoring.score_project(None, RUN, project)
    assert counts["llm_calls"] == 0
    assert counts["scored"] == 0


async def test_low_scores_are_stored_without_evidence(world: World) -> None:
    world.score = 20
    world.candidates = [vacancy("Head of Marketing")]
    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts["scored"] == 1
    assert world.evidence == []


async def test_call_cap_leaves_the_rest_unscored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "refresh_max_llm_calls", 1)
    world.candidates = [
        vacancy(f"Director {n}") for n in range(scoring.SCORE_BATCH + 5)
    ]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts["llm_calls"] == 1
    assert counts["scored"] == scoring.SCORE_BATCH
    assert counts["unscored"] == 5


def counting_llm(world: World, fail_on: int | None = None) -> tuple[Any, dict]:
    # A get_llm that tracks how many calls are in flight at once, answers like
    # the world's reply, and raises on the given call number.
    seen = {"calls": 0, "in_flight": 0, "most": 0}

    def get_llm(kind: str) -> Any:
        async def ainvoke(messages: list, response_format: type, config: dict):
            seen["calls"] += 1
            number = seen["calls"]
            seen["in_flight"] += 1
            seen["most"] = max(seen["most"], seen["in_flight"])
            await asyncio.sleep(0.01)
            seen["in_flight"] -= 1
            if number == fail_on:
                raise TimeoutError("LLM timed out")
            text = messages[-1].content
            keys = [
                line.split("]")[0][1:] for line in text.splitlines() if line[:2] == "[R"
            ]
            reply = RoleScoreList(
                scores=[role_score(k, world.score, ["Finance lead"]) for k in keys]
            )
            return AIMessage(
                reply.model_dump_json(),
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "total_tokens": 120,
                },
            )

        return SimpleNamespace(ainvoke=ainvoke)

    return get_llm, seen


async def test_batches_are_scored_a_few_at_a_time(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "refresh_score_concurrency", 2)
    get_llm, seen = counting_llm(world)
    monkeypatch.setattr(llm, "get_llm", get_llm)
    world.candidates = [
        vacancy(f"Director {n}") for n in range(scoring.SCORE_BATCH * 4)
    ]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert seen["calls"] == 4
    assert seen["most"] == 2
    assert counts["llm_calls"] == 4
    assert counts["scored"] == scoring.SCORE_BATCH * 4
    assert counts["unscored"] == 0
    assert len(world.saved) == scoring.SCORE_BATCH * 4


async def test_cap_applies_across_waves(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "refresh_score_concurrency", 2)
    monkeypatch.setattr(get_settings(), "refresh_max_llm_calls", 3)
    get_llm, seen = counting_llm(world)
    monkeypatch.setattr(llm, "get_llm", get_llm)
    world.candidates = [
        vacancy(f"Director {n}") for n in range(scoring.SCORE_BATCH * 4)
    ]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert seen["calls"] == 3
    assert counts["scored"] == scoring.SCORE_BATCH * 3
    assert counts["unscored"] == scoring.SCORE_BATCH


async def test_a_failed_call_leaves_only_its_batch_unscored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    get_llm, seen = counting_llm(world, fail_on=2)
    monkeypatch.setattr(llm, "get_llm", get_llm)
    world.candidates = [
        vacancy(f"Director {n}") for n in range(scoring.SCORE_BATCH * 3)
    ]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts["llm_calls"] == 3
    assert counts["scored"] == scoring.SCORE_BATCH * 2
    assert counts["unscored"] == scoring.SCORE_BATCH
    assert len(world.saved) == scoring.SCORE_BATCH * 2


async def test_role_without_reasons_is_not_stored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = RoleScoreList(scores=[role_score("R1", 90, [" "])])
    monkeypatch.setattr(llm, "get_llm", fake_llm({"RoleScoreList": empty}, [], []))
    world.candidates = [vacancy("CFO")]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts == counts | {"scored": 0, "unscored": 1}
    assert world.saved == {}


async def test_part_scores_are_clamped(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply = RoleScoreList(
        scores=[
            role_score(
                "R1",
                130,
                ["Finance lead"],
                agency_demand=DimensionScore(score=-5, reason=" No agencies "),
            )
        ]
    )
    monkeypatch.setattr(llm, "get_llm", fake_llm({"RoleScoreList": reply}, [], []))
    cfo = vacancy("CFO")
    world.candidates = [cfo]

    await scoring.score_project(None, RUN, {"id": PROJECT, "criteria": CRITERIA})
    row = world.saved[cfo["id"]]
    assert row["relevance_score"] == 100
    assert row["score_dimensions"][-1] == {
        "dimension": "agency_demand",
        "score": 0,
        "reason": "No agencies",
    }


async def test_role_with_a_part_missing_its_reason_is_not_stored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply = RoleScoreList(
        scores=[
            role_score(
                "R1", 90, ["Finance lead"], location=DimensionScore(score=90, reason="")
            )
        ]
    )
    monkeypatch.setattr(llm, "get_llm", fake_llm({"RoleScoreList": reply}, [], []))
    world.candidates = [vacancy("CFO")]

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts == counts | {"scored": 0, "unscored": 1}
    assert world.saved == {}


async def test_scored_role_ruled_out_by_new_criteria_is_zeroed(world: World) -> None:
    sdr = vacancy("SDR Director", scored_at=datetime.now(UTC))
    unscored = vacancy("SDR Team Director")
    world.candidates = [sdr, unscored, vacancy("CFO")]
    criteria = {**CRITERIA, "exclude_role_keywords": ["SDR"]}

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": criteria}
    )

    assert counts["rule_filtered"] == 2
    assert counts["scored"] == 1
    row = world.saved[sdr["id"]]
    reason = 'Excluded by project filter: Title matches excluded "SDR"'
    assert row["relevance_score"] == 0
    assert row["score_reasons"] == [{"reason": reason, "evidence_url": sdr["url"]}]
    assert [d["dimension"] for d in row["score_dimensions"]] == list(DIMENSIONS)
    assert all(d["score"] == 0 for d in row["score_dimensions"])
    # A role never scored is stored at 0 too, with the same reason.
    assert world.saved[unscored["id"]]["relevance_score"] == 0
    assert world.saved[unscored["id"]]["score_reasons"][0]["reason"] == reason
    assert "SDR Director at" not in world.prompts[0][-1].content
    # Excluded roles are never company evidence.
    assert {e["vacancy_id"] for e in world.evidence} == {world.candidates[2]["id"]}


async def test_ruled_out_role_is_not_a_candidate_again(world: World) -> None:
    analyst = vacancy("Finance Analyst")
    world.candidates = [analyst]
    project = {"id": PROJECT, "criteria": CRITERIA}
    await scoring.score_project(None, RUN, project)

    counts = await scoring.score_project(None, RUN, project)

    assert world.saved[analyst["id"]]["relevance_score"] == 0
    assert counts["rule_filtered"] == 0
    assert counts["llm_calls"] == 0


async def test_workplace_preference_reaches_the_prompt(world: World) -> None:
    world.candidates = [vacancy("CFO", workplace_model="onsite"), vacancy("CFO")]
    criteria = {**CRITERIA, "workplace_models": ["remote"], "regions": ["Leeds"]}

    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": criteria}
    )

    assert counts["rule_filtered"] == 1
    prompt = world.prompts[0][-1].content
    assert "Workplace models wanted: remote" in prompt
    assert "Cities or regions within those locations: Leeds" in prompt


async def test_company_news_reaches_the_prompt(world: World) -> None:
    world.candidates = [vacancy("CFO")]
    world.signals = {
        COMPANY: [
            {
                "kind": "funding",
                "published_at": datetime(2026, 10, 14, tzinfo=UTC),
                "summary": "Raised a $40m Series B.",
            }
        ]
    }
    await scoring.score_project(None, RUN, {"id": PROJECT, "criteria": CRITERIA})
    assert world.signals_asked == [(ORG, [COMPANY])]
    prompt = world.prompts[0][-1].content
    assert "company news (funding, 2026-10-14): Raised a $40m Series B." in prompt


async def test_search_roles_are_scored_as_unconfirmed(world: World) -> None:
    world.candidates = [vacancy("CFO", source="search", status="unverified")]
    counts = await scoring.score_project(
        None, RUN, {"id": PROJECT, "criteria": CRITERIA}
    )
    assert counts["scored"] == 1
    prompt = world.prompts[0][-1].content
    assert "found by web search, not confirmed live" in prompt
    # Its advert is search evidence, not the company's own feed.
    [evidence] = world.evidence
    assert evidence["source_type"] == "search"
