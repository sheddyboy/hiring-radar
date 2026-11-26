from typing import Any
from uuid import uuid4

import pytest

from app.features.opportunities import checks, hiring_manager, prompts, queries
from app.features.opportunities.shapes import HiringManagerGuess
from app.features.projects import queries as project_queries

ORG = uuid4()
PROJECT = uuid4()
RUN = {"id": uuid4(), "org_id": ORG, "project_id": PROJECT, "payload": {}}
REASON = "A first CFO at a Series C company reports to the CEO."
USAGE = {"llm_calls": 1, "input_tokens": 100, "output_tokens": 20}


def opportunity(**kw: Any) -> dict:
    return {
        "id": uuid4(),
        "company_name": "Northwind Pay",
        "company_domain": "northwindpay.example",
        "company_sector": "Payments",
        "company_size_band": "201-500 employees",
        "company_funding_stage": "Series C",
        "company_summary": "Payment infrastructure for UK marketplaces.",
        "vacancy_title": "Chief Financial Officer",
        "vacancy_location": "London",
        "vacancy_seniority": "executive",
        "vacancy_extract": "Lead finance as we scale across Europe.",
        "signal_kind": None,
        "signal_summary": None,
        "hiring_manager_role": None,
    } | kw


def guess(**kw: Any) -> HiringManagerGuess:
    return HiringManagerGuess(
        **{
            "role": "CEO",
            "reason": REASON,
            "confidence": "high",
            "alternatives": ["Chair of the board"],
        }
        | kw
    )


class World:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.replies: list[HiringManagerGuess | None] = []
        self.saved: list[tuple] = []
        self.events: list[tuple] = []
        self.progress: list[str] = []
        self.prompts: list[str] = []
        self.on_call = None  # runs after each LLM call, to add rows mid-run
        self.changed_meanwhile = False


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def get_project(conn, org_id, project_id):
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_pending(conn, org_id, project_id, limit):
        assert (org_id, project_id) == (ORG, PROJECT)
        return [r for r in w.rows if r["hiring_manager_role"] is None][:limit]

    async def set_guess(conn, org_id, opportunity_id, values):
        if w.changed_meanwhile:
            return False
        w.saved.append((opportunity_id, values))
        row = next(r for r in w.rows if r["id"] == opportunity_id)
        row.update(values)
        return True

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((opportunity_id, kind, data, actor_id))

    async def call_llm(node, kind, schema, messages):
        assert (node, kind, schema) == ("hiring_manager", "fast", HiringManagerGuess)
        w.prompts.append(messages[-1].content)
        reply = w.replies.pop(0) if w.replies else guess()
        if w.on_call:
            w.on_call()
        return reply, USAGE

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        w.progress.append(message)

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_pending", list_pending)
    monkeypatch.setattr(queries, "set_guess", set_guess)
    monkeypatch.setattr(queries, "add_event", add_event)
    monkeypatch.setattr(hiring_manager, "call_llm", call_llm)
    monkeypatch.setattr(hiring_manager, "emit_event", emit_event)
    return w


async def test_fills_the_likely_hiring_manager(world: World) -> None:
    o = opportunity()
    world.rows.append(o)
    stats = await hiring_manager.run(None, RUN)
    assert stats["opportunities"] == 1 and stats["filled"] == 1
    assert stats["llm_calls"] == 1 and stats["input_tokens"] == 100
    [(oid, values)] = world.saved
    assert oid == o["id"]
    assert values == {
        "hiring_manager_role": "CEO",
        "hiring_manager_reason": REASON,
        "hiring_manager_alternatives": ["Chair of the board"],
        "hiring_manager_confidence": "high",
    }
    [(_, kind, data, actor)] = world.events
    assert kind == "hiring_manager_set" and actor is None
    assert data["role"] == "CEO" and data["confidence"] == "high"
    assert world.progress == [
        "Northwind Pay: Chief Financial Officer: likely hiring manager CEO (high)"
    ]


@pytest.mark.parametrize(
    "reply",
    [
        guess(role="jane.doe@northwindpay.example"),
        guess(reason="See https://northwindpay.example/team for who runs finance."),
        guess(role="   "),
        guess(role="The person who currently leads the company as its chief executive"),
    ],
)
async def test_drops_a_reply_that_is_not_a_role(
    world: World, reply: HiringManagerGuess
) -> None:
    world.rows.append(opportunity())
    world.replies.append(reply)
    stats = await hiring_manager.run(None, RUN)
    # Tried once only: a dropped one stays blank for the next run, not this one.
    assert stats["opportunities"] == 1 and stats["dropped"] == 1
    assert world.saved == [] and world.events == [] and world.progress == []


async def test_no_reply_leaves_it_blank(world: World) -> None:
    world.rows.append(opportunity())
    world.replies.append(None)
    stats = await hiring_manager.run(None, RUN)
    assert stats["llm_no_reply"] == 1 and stats["filled"] == 0
    assert world.saved == []


async def test_never_overwrites_a_change_made_meanwhile(world: World) -> None:
    world.rows.append(opportunity())
    world.changed_meanwhile = True
    stats = await hiring_manager.run(None, RUN)
    assert stats["changed_meanwhile"] == 1 and stats["filled"] == 0
    assert world.events == []


async def test_picks_up_one_pursued_while_it_ran(world: World) -> None:
    world.rows.append(opportunity())
    late = opportunity(company_name="Tallyhawk", vacancy_title="COO")

    def pursue_late() -> None:
        if late not in world.rows:
            world.rows.append(late)

    world.on_call = pursue_late
    stats = await hiring_manager.run(None, RUN)
    assert stats["opportunities"] == 2 and stats["filled"] == 2
    assert [oid for oid, _ in world.saved][-1] == late["id"]


async def test_stops_at_the_run_cap(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hiring_manager, "MAX_PER_RUN", 2)
    world.rows.extend(opportunity() for _ in range(3))
    stats = await hiring_manager.run(None, RUN)
    assert stats["opportunities"] == 2 and len(world.saved) == 2


async def test_unknown_project_fails(world: World) -> None:
    with pytest.raises(ValueError, match="Project not found"):
        await hiring_manager.run(None, RUN | {"project_id": uuid4()})


async def test_signal_led_prompt(world: World) -> None:
    world.rows.append(
        opportunity(
            vacancy_title=None,
            signal_kind="expansion",
            signal_summary="Tallyhawk opened a Berlin office.",
        )
    )
    await hiring_manager.run(None, RUN)
    [prompt] = world.prompts
    assert "Signal: expansion: Tallyhawk opened a Berlin office." in prompt
    assert "Vacancy:" not in prompt
    assert world.progress[0].startswith("Northwind Pay: expansion news:")


def test_prompt_lines_and_rules() -> None:
    o = opportunity(vacancy_extract="x" * 900, company_summary=None)
    text = prompts.hiring_manager(o)[1].content
    assert text.splitlines()[:2] == [
        "Company: Northwind Pay (northwindpay.example)",
        "Sector: Payments",
    ]
    assert "Vacancy: Chief Financial Officer" in text
    assert "About:" not in text
    assert "x" * prompts.MAX_EXTRACT in text and "x" * 501 not in text
    assert "Never give a person's name" in prompts.SYSTEM


def test_checked_guess_cleans_alternatives() -> None:
    values = checks.checked_guess(
        "  Chief  Executive Officer ",
        "Reports to the CEO.",
        ["chief executive officer", "Chair", "Chair", "a@b.example", "CFO", "COO"],
    )
    assert values == {
        "hiring_manager_role": "Chief Executive Officer",
        "hiring_manager_reason": "Reports to the CEO.",
        "hiring_manager_alternatives": ["Chair", "CFO"],
    }


def test_checked_guess_caps_the_reason() -> None:
    values = checks.checked_guess("CEO", "word " * 200, [])
    assert len(values["hiring_manager_reason"]) == checks.MAX_REASON_CHARS


def test_checked_guess_drops_the_role_under_another_name() -> None:
    # Seen live (24 Nov 2026): "CEO" came back with "Chief Executive Officer"
    # as an alternative.
    values = checks.checked_guess(
        "CEO",
        "Reports to the CEO.",
        ["Chair of the board", "Chief Executive Officer", "Chairman", "COO"],
    )
    assert values["hiring_manager_alternatives"] == ["Chair of the board", "COO"]
