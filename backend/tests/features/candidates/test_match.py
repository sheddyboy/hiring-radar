import logging
from typing import Any
from uuid import uuid4

import pytest

from app.features.candidates import candidate_match, queries
from app.features.candidates.shapes import CandidatePick
from app.features.opportunities import queries as opportunity_queries
from app.features.projects import queries as project_queries

ORG = uuid4()
PROJECT = uuid4()
OPP = uuid4()
RUN = {
    "id": uuid4(),
    "org_id": ORG,
    "project_id": PROJECT,
    "payload": {"opportunity_id": str(OPP)},
}
USAGE = {"llm_calls": 1, "input_tokens": 900, "output_tokens": 60}
SECRET = "Took an investing product live"


def cand(headline: str, sectors: list[str]) -> dict:
    return {
        "id": uuid4(),
        "headline": headline,
        "current_title": "Chief Operating Officer",
        "seniority": "executive",
        "sectors": sectors,
        "achievements": [SECRET],
        "status": "active",
    }


POOL = [
    cand("COO who scaled a consumer fintech", ["Fintech"]),
    cand("COO in healthtech", ["Healthtech"]),
]


class World:
    def __init__(self) -> None:
        self.allowed = True
        self.existing: dict | None = None
        self.reply: CandidatePick | None = CandidatePick(
            candidate="C1",
            score=88,
            reasons=["Scaled operations at a consumer fintech."],
            runner_up="C2",
        )
        self.saved: list[tuple] = []
        self.events: list[tuple] = []
        self.progress: list[str] = []
        self.prompt = ""
        self.pool = list(POOL)
        self.save_ok = True


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def org_people_allowed(conn, org_id):
        return w.allowed

    async def get_opportunity(conn, org_id, opportunity_id):
        if (org_id, opportunity_id) != (ORG, OPP):
            return None
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_name": "Brightvault",
            "company_domain": "brightvault.example",
            "company_sector": "Fintech",
            "vacancy_title": "Chief Operating Officer",
            "vacancy_seniority": "executive",
            "hiring_manager_role": "CEO",
        }

    async def get_project(conn, org_id, project_id):
        return {"id": project_id, "criteria": {"sectors": ["Fintech"]}}

    async def get_pick(conn, org_id, opportunity_id):
        return w.existing

    async def list_candidates(conn, org_id, status="active"):
        return w.pool

    async def save_pick(conn, org_id, opportunity_id, values, over_consultant):
        assert over_consultant is False
        w.saved.append(values)
        return w.save_ok

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data, actor_id))

    async def call_llm(node, kind, schema, messages):
        assert (node, kind, schema) == ("candidate_match", "smart", CandidatePick)
        w.prompt = messages[-1].content
        return w.reply, USAGE

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        w.progress.append(message)

    monkeypatch.setattr(candidate_match, "org_people_allowed", org_people_allowed)
    monkeypatch.setattr(opportunity_queries, "get_opportunity", get_opportunity)
    monkeypatch.setattr(opportunity_queries, "add_event", add_event)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    for fn in (get_pick, list_candidates, save_pick):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(candidate_match, "call_llm", call_llm)
    monkeypatch.setattr(candidate_match, "emit_event", emit_event)
    return w


async def test_picks_from_the_shortlist(world: World, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        stats = await candidate_match.run(None, RUN)
    assert stats["outcome"] == "picked" and stats["score"] == 88
    assert stats["shortlisted"] == 2 and stats["input_tokens"] == 900
    [values] = world.saved
    assert values["candidate_id"] == POOL[0]["id"] and values["source"] == "llm"
    assert values["run_id"] == RUN["id"]
    [(kind, data, actor)] = world.events
    assert kind == "candidate_picked" and actor is None
    assert data["headline"] == "COO who scaled a consumer fintech"
    assert "[C1] COO who scaled a consumer fintech" in world.prompt
    assert "Likely hiring manager: CEO" in world.prompt
    # The fintech profile is ranked first for a fintech company.
    assert world.prompt.index("consumer fintech") < world.prompt.index("healthtech")
    assert SECRET not in caplog.text


@pytest.mark.parametrize(
    "reply",
    [
        CandidatePick(candidate="C9", score=80, reasons=["Good fit."], runner_up=""),
        CandidatePick(
            candidate="C1", score=80, reasons=["Call 07700 900123"], runner_up=""
        ),
        CandidatePick(candidate="C1", score=80, reasons=[], runner_up=""),
    ],
)
async def test_drops_an_unusable_reply(world: World, reply: CandidatePick) -> None:
    world.reply = reply
    stats = await candidate_match.run(None, RUN)
    assert stats["outcome"] == "dropped"
    assert world.saved == [] and world.events == []


async def test_clamps_score_and_trims_reasons(world: World) -> None:
    world.reply = CandidatePick(
        candidate=" c2 ",
        score=140,
        reasons=["a.", "b.", "c.", "d.", "see www.x.example"],
        runner_up="",
    )
    await candidate_match.run(None, RUN)
    [values] = world.saved
    assert values["score"] == 100 and values["reasons"] == ["a.", "b.", "c."]


async def test_no_reply_saves_nothing(world: World) -> None:
    world.reply = None
    assert (await candidate_match.run(None, RUN))["outcome"] == "llm_no_reply"
    assert world.saved == []


async def test_a_consultant_choice_is_kept(world: World) -> None:
    world.existing = {"source": "consultant"}
    stats = await candidate_match.run(None, RUN)
    assert stats["outcome"] == "kept_consultant" and stats["llm_calls"] == 0
    world.existing = None
    world.save_ok = False
    assert (await candidate_match.run(None, RUN))["outcome"] == "kept_consultant"
    assert world.events == []


async def test_empty_pool(world: World) -> None:
    world.pool = []
    stats = await candidate_match.run(None, RUN)
    assert stats["outcome"] == "no_candidates" and stats["llm_calls"] == 0
    assert world.progress == ["No active candidates"]


async def test_refuses_outside_a_demo_org(world: World) -> None:
    world.allowed = False
    with pytest.raises(ValueError, match="demo org"):
        await candidate_match.run(None, RUN)


@pytest.mark.parametrize(
    "run",
    [
        RUN | {"payload": {}},
        RUN | {"payload": {"opportunity_id": str(uuid4())}},
        RUN | {"project_id": uuid4()},
    ],
)
async def test_bad_payloads_fail(world: World, run: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        await candidate_match.run(None, run)
