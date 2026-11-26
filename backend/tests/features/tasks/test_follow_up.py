import logging
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.features.candidates import queries as candidate_queries
from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import draft
from app.features.outreach import queries as outreach_queries
from app.features.outreach.shapes import Claim, OutreachDraft
from app.features.signals import queries as signal_queries
from app.features.tasks import follow_up, queries, stops

ORG = uuid4()
PROJECT = uuid4()
OPP = uuid4()
TASK = uuid4()
CANDIDATE = uuid4()
CONTACT = uuid4()
USER = uuid4()
RUN = {
    "id": uuid4(),
    "org_id": ORG,
    "project_id": PROJECT,
    "created_by": USER,
    "payload": {"task_id": str(TASK)},
}
SENT = datetime(2026, 11, 19, 10, tzinfo=UTC)
FIRST = {
    "id": uuid4(),
    "kind": "first_touch",
    "status": "sent",
    "subject": "A CFO for Northwind Pay's next stage",
    "body": "Hello Tamsin,\n\nCongratulations on the $90m Series C.",
    "sent_at": SENT,
}
BODY = (
    "Hello Tamsin,\n\nA quick follow-up: the CFO I mentioned also led a $70m "
    "Series C process.\n\nDemo Consultant"
)


class World:
    def __init__(self) -> None:
        self.allowed = True
        self.task = {
            "id": TASK,
            "opportunity_id": OPP,
            "kind": "email",
            "step": 1,
            "status": "open",
            "due_on": date(2026, 11, 24),
        }
        self.stop: tuple[str, str] | None = None
        self.messages = [FIRST]
        self.reply: OutreachDraft | None = OutreachDraft(
            subject="Anything",
            body=BODY,
            claims=[Claim(text="led a $70m Series C process", facts=["F5"])],
        )
        self.saved: list[tuple] = []
        self.events: list[tuple] = []
        self.prompt = ""
        self.submitted = False


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def org_people_allowed(conn, org_id):
        return w.allowed

    async def get_task(conn, org_id, task_id):
        return dict(w.task) if task_id == TASK else None

    async def get_opportunity(conn, org_id, opportunity_id):
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_id": uuid4(),
            "company_name": "Northwind Pay",
            "company_domain": "northwindpay.example",
            "vacancy_title": "Chief Financial Officer",
            "hiring_manager_role": "CEO",
            "contact_id": CONTACT,
        }

    async def apply_stops(conn, org_id, o, actor_id=None):
        return w.stop

    async def opportunity_messages(conn, org_id, opportunity_id):
        return w.messages

    async def get_pick(conn, org_id, opportunity_id):
        return {"candidate_id": CANDIDATE}

    async def get_candidate(conn, org_id, cid):
        return {
            "id": cid,
            "headline": "CFO who took a UK payments scale-up from Series B to C",
            "current_title": "Chief Financial Officer",
            "achievements": ["Led a $70m Series C process"],
        }

    async def get_contact(conn, org_id, cid):
        return {"id": cid, "full_name": "Tamsin Okonkwo-Reyes", "job_title": "CEO"}

    async def recent_signals(conn, org_id, company_ids):
        return {}

    async def get_profile(conn, uid):
        return {"full_name": "Demo Consultant", "org_name": "Demo Search Partners"}

    async def call_llm(node, kind, schema, messages):
        assert (node, kind, schema) == ("follow_up_draft", "smart", OutreachDraft)
        w.prompt = messages[-1].content
        return w.reply, {"llm_calls": 1, "input_tokens": 700, "output_tokens": 120}

    async def save_follow_up(conn, org_id, opportunity_id, task_id, values):
        if w.submitted:
            return None
        w.saved.append((task_id, values))
        return uuid4()

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data))

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        pass

    for target, fn in [
        (follow_up, org_people_allowed),
        (follow_up, call_llm),
        (follow_up, emit_event),
        (draft, get_profile),
        (queries, get_task),
        (stops, apply_stops),
        (opportunity_queries, get_opportunity),
        (opportunity_queries, add_event),
        (outreach_queries, opportunity_messages),
        (outreach_queries, save_follow_up),
        (candidate_queries, get_pick),
        (candidate_queries, get_candidate),
        (contact_queries, get_contact),
        (signal_queries, recent_signals),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return w


async def test_drafts_a_threaded_follow_up_from_the_facts(world: World, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        stats = await follow_up.run(None, RUN)
    assert stats["outcome"] == "drafted" and stats["step"] == 1 and stats["flags"] == 0
    [(task_id, values)] = world.saved
    assert task_id == TASK
    assert values["subject"] == "Re: A CFO for Northwind Pay's next stage"
    assert values["candidate_id"] == CANDIDATE and values["contact_id"] == CONTACT
    earlier = values["facts"][-1]
    assert earlier["kind"] == "earlier_email" and "19 Nov 2026" in earlier["text"]
    # The prompt names the step and carries the first email as context only.
    assert (
        "Follow-up: 1" in world.prompt and "Congratulations on the $90m" in world.prompt
    )
    assert world.events[0][0] == "draft_created" and world.events[0][1]["step"] == 1
    assert "Tamsin" not in caplog.text and "Series C" not in caplog.text


async def test_flags_what_is_not_in_the_facts(world: World) -> None:
    world.reply = OutreachDraft(
        subject="x", body="Hello Tamsin,\n\nAfter your £45m round...", claims=[]
    )
    stats = await follow_up.run(None, RUN)
    assert stats["flags"] == 1
    assert world.saved[0][1]["flags"][0]["reason"] == "not_in_facts"


async def test_a_stopped_task_is_never_drafted(world: World) -> None:
    world.stop = ("replied", "They replied")
    stats = await follow_up.run(None, RUN)
    assert stats["outcome"] == "stopped" and stats["reason"] == "replied"
    assert world.saved == []


@pytest.mark.parametrize("status", ["done", "skipped", "stopped"])
async def test_only_an_open_task(world: World, status: str) -> None:
    world.task["status"] = status
    stats = await follow_up.run(None, RUN)
    assert stats["outcome"] == f"task_{status}" and world.saved == []


async def test_needs_the_first_email_sent_and_a_demo_org(world: World) -> None:
    world.messages = [FIRST | {"status": "pending"}]
    with pytest.raises(ValueError, match="first email"):
        await follow_up.run(None, RUN)
    world.allowed = False
    with pytest.raises(ValueError, match="demo org"):
        await follow_up.run(None, RUN)


async def test_keeps_a_follow_up_submitted_meanwhile(world: World) -> None:
    world.submitted = True
    stats = await follow_up.run(None, RUN)
    assert stats["outcome"] == "already_submitted" and world.events == []
