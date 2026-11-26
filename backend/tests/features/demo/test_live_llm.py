"""DEMO_LIVE_LLM: in replay, the nodes in LIVE_LLM_NODES call OpenAI for real
while every other node and all HTTP keep replaying (slice 28)."""

from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.config import get_settings
from app.features.candidates import prompts as candidate_prompts
from app.features.candidates.shapes import CandidatePick
from app.features.demo.build import load_data
from app.features.demo.limits import LIVE_LLM_NODES, live_llm
from app.features.opportunities import prompts
from app.features.opportunities.shapes import HiringManagerGuess
from app.features.outreach import checks
from app.features.outreach import prompts as outreach_prompts
from app.features.outreach.facts import build_facts
from app.features.outreach.shapes import OutreachDraft
from app.features.vacancies.prompts import RoleScoreList
from app.integrations import llm

LIVE_REPLY = HiringManagerGuess(
    role="Founder", reason="Live answer.", confidence="low", alternatives=[]
).model_dump_json()


@pytest.fixture
def openai(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    # Stands in for ChatOpenAI and records which nodes reached it.
    called: list[str] = []

    async def ainvoke(messages: list, response_format: type, config: dict) -> Any:
        called.append(config["run_name"])
        return AIMessage(
            LIVE_REPLY,
            usage_metadata={"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
        )

    monkeypatch.setattr(llm, "get_llm", lambda kind: SimpleNamespace(ainvoke=ainvoke))
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    return called


def messages(name: str, domain: str, title: str) -> list:
    o = {"company_name": name, "company_domain": domain, "vacancy_title": title}
    return prompts.hiring_manager(o)


async def test_off_by_default_so_replay_answers(openai: list[str]) -> None:
    reply, usage = await llm.call_llm(
        "hiring_manager",
        "fast",
        HiringManagerGuess,
        messages("Brightvault", "brightvault.example", "Chief Operating Officer"),
    )
    assert openai == []
    assert reply.role == "CEO" and reply.confidence == "high"
    assert usage["input_tokens"] == 0


async def test_on_sends_listed_nodes_to_openai_only(
    openai: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "demo_live_llm", True)
    reply, usage = await llm.call_llm(
        "hiring_manager",
        "fast",
        HiringManagerGuess,
        messages("Brightvault", "brightvault.example", "Chief Operating Officer"),
    )
    assert openai == ["hiring_manager.llm"]
    assert reply.role == "Founder" and usage["input_tokens"] == 5
    # A node not in the list still replays: refresh scoring stays deterministic.
    scores, _ = await llm.call_llm("score_relevance", "smart", RoleScoreList, [])
    assert openai == ["hiring_manager.llm"]
    assert scores.scores == []


def test_live_needs_replay_and_a_listed_node(monkeypatch: pytest.MonkeyPatch) -> None:
    assert set(LIVE_LLM_NODES) == {
        "hiring_manager",
        "candidate_match",
        "outreach_draft",
        "follow_up_draft",
        "reply_classify",
        "discovery_plan",
        "score_fit",
        "enrich_company",
    }
    assert not live_llm("hiring_manager")
    monkeypatch.setattr(get_settings(), "demo_live_llm", True)
    assert live_llm("hiring_manager") and not live_llm("score_relevance")


async def test_unknown_role_gets_the_fallback(openai: list[str]) -> None:
    reply, _ = await llm.call_llm(
        "hiring_manager",
        "fast",
        HiringManagerGuess,
        messages("Northwind Pay", "northwindpay.example", "Senior Backend Engineer"),
    )
    assert reply.confidence == "low" and reply.reason.startswith("Demo replay")


def test_every_replayed_answer_names_a_seeded_role() -> None:
    data = load_data()
    companies = {c["key"]: c for c in data["companies"]}
    for item in data["replay"]["hiring_manager"]:
        titles = [v["title"] for v in companies[item["company"]]["vacancies"]]
        assert item["title"] in titles, item
        HiringManagerGuess.model_validate(
            {k: item[k] for k in ("role", "reason", "confidence", "alternatives")}
        )


async def test_candidate_match_replay_falls_back_to_the_rules_first_choice(
    openai: list[str],
) -> None:
    o = {"company_name": "Brightvault", "company_domain": "brightvault.example"}
    o |= {"vacancy_title": "Chief Operating Officer"}
    shortlist = [
        {"headline": "COO who scaled a consumer fintech", "current_title": "COO"}
        | {"seniority": "executive", "sectors": ["Fintech"], "achievements": []},
    ]
    reply, _ = await llm.call_llm(
        "candidate_match",
        "smart",
        CandidatePick,
        candidate_prompts.candidate_match(o, shortlist),
    )
    assert openai == []
    assert reply.candidate == "C1" and reply.reasons[0].startswith("Demo replay")


async def test_candidate_match_replay_uses_the_recorded_pick(openai: list[str]) -> None:
    data = load_data()
    by_key = {c["key"]: c for c in data["candidates"]}
    # The recorded candidate second on the shortlist, so C2 proves the lookup.
    shortlist = [by_key["cfo_lending"], by_key["coo_consumer"]]
    o = {"company_name": "Brightvault", "company_domain": "brightvault.example"}
    o |= {"vacancy_title": "Chief Operating Officer"}
    reply, _ = await llm.call_llm(
        "candidate_match",
        "smart",
        CandidatePick,
        candidate_prompts.candidate_match(o, shortlist),
    )
    assert reply.candidate == "C2" and reply.score == 90


async def test_outreach_replay_fallback_passes_the_fact_checks(
    openai: list[str],
) -> None:
    o = {
        "company_name": "Tallyhawk",
        "company_domain": "tallyhawk.example",
        "company_sector": "Spend management",
        "vacancy_title": "Chief Operating Officer",
        "vacancy_location": "London",
        "hiring_manager_role": "CEO",
    }
    candidate = {
        "headline": "COO who scaled a Series B company into Germany",
        "current_title": "Chief Operating Officer",
        "achievements": ["Opened two EU entities in 18 months"],
    }
    contact = {"full_name": "Rosalind Achterberg", "job_title": "CEO"}
    sender = {"name": "Demo Consultant", "firm": "Demo Search Partners"}
    facts = build_facts(o, [], candidate, contact, sender)
    reply, _ = await llm.call_llm(
        "outreach_draft",
        "smart",
        OutreachDraft,
        outreach_prompts.outreach_draft(o, facts),
    )
    assert openai == []
    assert reply.body.startswith("Hello Rosalind,")
    assert "Demo Consultant, Demo Search Partners" in reply.body
    claims = [c.model_dump() for c in reply.claims]
    assert checks.all_flags(reply.subject, reply.body, facts, claims) == []


async def test_outreach_replay_uses_the_recorded_draft(openai: list[str]) -> None:
    data = load_data()
    by_key = {c["key"]: c for c in data["candidates"]}
    o = {
        "company_name": "Brightvault",
        "company_domain": "brightvault.example",
        "company_sector": "Fintech",
        "vacancy_title": "Chief Operating Officer",
        "vacancy_location": "Manchester",
        "hiring_manager_role": "CEO",
    }
    growth = "Brightvault plans to grow its Manchester team by 80 people this year."
    signals = [
        {"summary": "Brightvault launched stocks and shares ISAs for its savers."},
        {"summary": growth},
    ]
    contact = {"full_name": "Isolde Brannigan", "job_title": "Chief Executive Officer"}
    facts = build_facts(o, signals, by_key["coo_consumer"], contact, data["sender"])
    reply, _ = await llm.call_llm(
        "outreach_draft",
        "smart",
        OutreachDraft,
        outreach_prompts.outreach_draft(o, facts),
    )
    assert reply.subject == "A COO who has launched ISAs before"
    assert reply.body.startswith("Hello Isolde,")
    claims = [c.model_dump() for c in reply.claims]
    assert checks.all_flags(reply.subject, reply.body, facts, claims) == []
