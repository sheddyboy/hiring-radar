import logging
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import queries as outreach_queries
from app.features.replies import classify, queries
from app.features.replies.shapes import ReplyClass

ORG = uuid4()
PROJECT = uuid4()
OPP = uuid4()
REPLY = uuid4()
RUN = {
    "id": uuid4(),
    "org_id": ORG,
    "project_id": PROJECT,
    "payload": {"reply_id": str(REPLY)},
}
BODY = "Hi, thanks for this. Could we speak next Tuesday at 10? Tamsin"


class World:
    def __init__(self) -> None:
        self.allowed = True
        self.reply: dict | None = {
            "id": REPLY,
            "opportunity_id": OPP,
            "class": None,
            "body": BODY,
            "received_on": date(2026, 11, 25),
        }
        self.answer: ReplyClass | None = ReplyClass(
            reply_class="meeting",
            confidence="high",
            reason="They propose a call next Tuesday.",
            next_step="Confirm the time and prepare the candidate brief.",
        )
        self.applied: list[tuple] = []
        self.updated: list[dict] = []
        self.events: list[tuple] = []
        self.prompt = ""


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def org_people_allowed(conn, org_id):
        return w.allowed

    async def get_reply(conn, org_id, reply_id):
        return dict(w.reply) if w.reply else None

    async def get_opportunity(conn, org_id, opportunity_id):
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_name": "Northwind Pay",
            "vacancy_title": "Chief Financial Officer",
        }

    async def opportunity_messages(conn, org_id, opportunity_id):
        return [
            {
                "status": "sent",
                "subject": "A CFO for Northwind Pay's next stage",
                "sent_at": datetime(2026, 11, 19, 10, tzinfo=UTC),
            }
        ]

    async def call_llm(node, kind, schema, messages):
        assert (node, kind, schema) == ("reply_classify", "fast", ReplyClass)
        w.prompt = messages[-1].content
        return w.answer, {"llm_calls": 1, "input_tokens": 300, "output_tokens": 60}

    async def apply_class(conn, org_id, reply, values, source, actor_id):
        w.applied.append((values["class"], source, values["run_id"]))

    async def update_reply(conn, org_id, reply_id, values):
        w.updated.append(values)

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data))

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        pass

    for target, fn in [
        (classify, org_people_allowed),
        (classify, call_llm),
        (classify, apply_class),
        (classify, emit_event),
        (queries, get_reply),
        (queries, update_reply),
        (opportunity_queries, get_opportunity),
        (opportunity_queries, add_event),
        (outreach_queries, opportunity_messages),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return w


async def test_classifies_and_applies(world: World, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        stats = await classify.run(None, RUN)
    assert stats["outcome"] == "classified" and stats["class"] == "meeting"
    assert world.applied == [("meeting", "llm", RUN["id"])]
    assert world.events == [
        (
            "reply_classified",
            {"reply_id": str(REPLY), "class": "meeting", "source": "llm"},
        )
    ]
    assert "Reply:\n" + BODY in world.prompt
    assert "19 Nov 2026" in world.prompt and "Received on: 2026-11-25" in world.prompt
    assert "Tuesday" not in caplog.text and "Tamsin" not in caplog.text


async def test_an_unusable_answer_leaves_it_for_the_consultant(world: World) -> None:
    world.answer = world.answer.model_copy(update={"reason": "Call +44 20 7946 0958"})
    stats = await classify.run(None, RUN)
    assert stats["outcome"] == "dropped" and world.applied == []
    assert world.updated == [{"run_id": RUN["id"]}]
    world.answer = None
    assert (await classify.run(None, RUN))["outcome"] == "llm_no_reply"


async def test_deleted_or_classified_replies_are_skipped(world: World) -> None:
    world.reply["class"] = "meeting"
    assert (await classify.run(None, RUN))["outcome"] == "already_classified"
    world.reply = None
    assert (await classify.run(None, RUN))["outcome"] == "deleted"
    assert world.applied == []


async def test_demo_orgs_only(world: World) -> None:
    world.allowed = False
    with pytest.raises(ValueError, match="demo org"):
        await classify.run(None, RUN)
