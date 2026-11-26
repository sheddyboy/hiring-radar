import logging
from typing import Any
from uuid import uuid4

import pytest

from app.features.candidates import queries as candidate_queries
from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import draft, queries
from app.features.outreach.shapes import Claim, OutreachDraft
from app.features.signals import queries as signal_queries

ORG = uuid4()
PROJECT = uuid4()
OPP = uuid4()
COMPANY = uuid4()
CANDIDATE = uuid4()
CONTACT = uuid4()
USER = uuid4()
RUN = {
    "id": uuid4(),
    "org_id": ORG,
    "project_id": PROJECT,
    "created_by": USER,
    "payload": {"opportunity_id": str(OPP)},
}
BODY = (
    "Hello Isolde,\n\nI am working with a COO who took an ISA live "
    "in seven months.\n\nDemo Consultant"
)


class World:
    def __init__(self) -> None:
        self.allowed = True
        self.blocked: str | None = None
        self.pick: dict | None = {"candidate_id": CANDIDATE}
        self.contact_id = CONTACT
        self.reply: OutreachDraft | None = OutreachDraft(
            subject="A COO for Brightvault",
            body=BODY,
            claims=[Claim(text="took an ISA live", facts=["F5"])],
        )
        self.saved: list[dict] = []
        self.events: list[tuple] = []
        self.prompt = ""
        self.submitted = False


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
            "company_id": COMPANY,
            "company_name": "Brightvault",
            "company_domain": "brightvault.example",
            "company_sector": "Fintech",
            "vacancy_title": "Chief Operating Officer",
            "vacancy_location": "Manchester",
            "hiring_manager_role": "CEO",
            "contact_id": w.contact_id,
        }

    async def blocked_reason(conn, org_id, domain, name):
        return w.blocked

    async def get_pick(conn, org_id, opportunity_id):
        return w.pick

    async def get_candidate(conn, org_id, cid):
        return {
            "id": cid,
            "headline": "COO who launched regulated investing products",
            "current_title": "Chief Operating Officer",
            "achievements": ["Took an ISA live in seven months"],
        }

    async def get_contact(conn, org_id, cid):
        return {"id": cid, "full_name": "Isolde Brannigan", "job_title": "CEO"}

    async def recent_signals(conn, org_id, company_ids):
        return {}

    async def get_profile(conn, uid):
        return {"full_name": "Demo Consultant", "org_name": "Demo Search Partners"}

    async def call_llm(node, kind, schema, messages):
        assert (node, kind, schema) == ("outreach_draft", "smart", OutreachDraft)
        w.prompt = messages[-1].content
        return w.reply, {"llm_calls": 1, "input_tokens": 600, "output_tokens": 150}

    async def save_draft(conn, org_id, opportunity_id, values):
        if w.submitted:
            return None
        w.saved.append(values)
        return uuid4()

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data))

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        pass

    for target, fn in [
        (draft, org_people_allowed),
        (draft, blocked_reason),
        (draft, get_profile),
        (draft, call_llm),
        (draft, emit_event),
        (opportunity_queries, get_opportunity),
        (opportunity_queries, add_event),
        (candidate_queries, get_pick),
        (candidate_queries, get_candidate),
        (contact_queries, get_contact),
        (signal_queries, recent_signals),
        (queries, save_draft),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return w


async def test_drafts_from_the_facts(world: World, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        stats = await draft.run(None, RUN)
    assert stats["outcome"] == "drafted" and stats["flags"] == 0
    [values] = world.saved
    assert values["subject"] == "A COO for Brightvault"
    assert values["candidate_id"] == CANDIDATE and values["contact_id"] == CONTACT
    assert values["flags"] == []
    kinds = [f["kind"] for f in values["facts"]]
    assert kinds == [
        "role",
        "company",
        "hiring_manager",
        "candidate",
        "achievement",
        "contact",
        "sender",
    ]
    assert "[F7] From: Demo Consultant, Demo Search Partners" in world.prompt
    assert "Vacancy: Chief Operating Officer" in world.prompt
    assert world.events == [
        ("draft_created", {"flags": 0, "candidate_id": str(CANDIDATE)})
    ]
    # Neither the body nor the contact's name reaches the logs.
    assert "Isolde" not in caplog.text and "ISA live" not in caplog.text


async def test_flags_are_saved_with_the_draft(world: World) -> None:
    world.reply = OutreachDraft(
        subject="A COO for Brightvault",
        body=BODY + "\nThey also raised £45m.",
        claims=[Claim(text="raised £45m", facts=[])],
    )
    stats = await draft.run(None, RUN)
    assert stats["flags"] == 2
    assert [f["reason"] for f in world.saved[0]["flags"]] == ["uncited", "not_in_facts"]


@pytest.mark.parametrize(
    "reply",
    [
        None,
        OutreachDraft(subject="", body="x", claims=[]),
        OutreachDraft(subject="s", body="x" * 1501, claims=[]),
    ],
)
async def test_unusable_replies_save_nothing(world: World, reply: Any) -> None:
    world.reply = reply
    stats = await draft.run(None, RUN)
    assert stats["outcome"] in ("llm_no_reply", "dropped")
    assert world.saved == [] and world.events == []


async def test_no_contact_means_no_contact_fact(world: World) -> None:
    world.contact_id = None
    await draft.run(None, RUN)
    assert "contact" not in [f["kind"] for f in world.saved[0]["facts"]]
    assert world.saved[0]["contact_id"] is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"pick": None}, "Pick a candidate"),
        ({"blocked": "This company is on the do-not-contact list"}, "do-not-contact"),
        ({"allowed": False}, "demo org"),
    ],
)
async def test_refusals(world: World, change: dict, message: str) -> None:
    for key, value in change.items():
        setattr(world, key, value)
    with pytest.raises(ValueError, match=message):
        await draft.run(None, RUN)
    assert world.saved == []


async def test_keeps_a_draft_submitted_while_it_ran(world: World) -> None:
    world.submitted = True
    stats = await draft.run(None, RUN)
    assert stats["outcome"] == "already_submitted" and world.events == []
