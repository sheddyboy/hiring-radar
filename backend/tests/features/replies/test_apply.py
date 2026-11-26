from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.replies import apply, queries
from app.features.tasks import stops

ORG = uuid4()
OPP = uuid4()
CONTACT = uuid4()
T1, T2 = uuid4(), uuid4()
RECEIVED = date(2026, 11, 25)


class World:
    def __init__(self) -> None:
        self.o = {
            "id": OPP,
            "stage": "contacted",
            "contact_id": CONTACT,
            "replied_at": None,
        }
        self.tasks = {T1: "open", T2: "open"}
        self.due = {T1: date(2026, 11, 26), T2: date(2026, 12, 2)}
        self.events: list[tuple] = []
        self.reply: dict = {
            "id": uuid4(),
            "opportunity_id": OPP,
            "class": None,
            "stage_before": None,
            "stopped_task_ids": [],
            "received_on": RECEIVED,
            "return_on": None,
        }
        self.unsubscribed = False
        self.others = 0


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def get_opportunity(conn, org_id, opportunity_id):
        return dict(w.o)

    async def update_opportunity(conn, org_id, opportunity_id, values):
        w.o |= values

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data))

    async def apply_stops(conn, org_id, o, actor_id=None):
        if o.get("replied_at"):
            for t, s in w.tasks.items():
                if s == "open":
                    w.tasks[t] = "stopped"
            return ("replied", "They replied")
        return None

    async def open_email_task_ids(conn, org_id, opportunity_id):
        return [t for t, s in w.tasks.items() if s == "open"]

    async def stopped_among(conn, org_id, ids):
        return [t for t in ids if w.tasks[t] == "stopped"]

    async def reopen_tasks(conn, org_id, ids):
        n = 0
        for t in ids:
            if w.tasks[t] == "stopped":
                w.tasks[t], n = "open", n + 1
        return n

    async def pause_tasks(conn, org_id, opportunity_id, until):
        moved = [t for t, s in w.tasks.items() if s == "open" and w.due[t] < until]
        for t in moved:
            w.due[t] = until
        return len(moved)

    async def other_real_replies(conn, org_id, opportunity_id, reply_id):
        return w.others

    async def update_reply(conn, org_id, reply_id, values):
        w.reply |= values

    async def get_contact(conn, org_id, cid):
        return {"id": cid, "unsubscribed_at": None}

    async def mark_unsubscribed(conn, org_id, cid):
        w.unsubscribed = True

    for target, fn in [
        (opportunity_queries, get_opportunity),
        (opportunity_queries, update_opportunity),
        (opportunity_queries, add_event),
        (stops, apply_stops),
        (queries, open_email_task_ids),
        (queries, stopped_among),
        (queries, reopen_tasks),
        (queries, pause_tasks),
        (queries, other_real_replies),
        (queries, update_reply),
        (contact_queries, get_contact),
        (contact_queries, mark_unsubscribed),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return w


def values(cls: str, **kw) -> dict:
    return {"class": cls, "confidence": "high", "reason": "r", "next_step": "n"} | kw


async def test_a_meeting_moves_the_stage_and_stops_follow_ups(world: World) -> None:
    await apply.apply_class(None, ORG, world.reply, values("meeting"), "llm", None)
    assert world.o["stage"] == "meeting" and world.o["replied_at"] is not None
    assert set(world.tasks.values()) == {"stopped"}
    assert (
        world.reply["class"] == "meeting" and world.reply["stage_before"] == "contacted"
    )
    assert set(world.reply["stopped_task_ids"]) == {str(T1), str(T2)}
    assert world.events[0][0] == "stage_changed"


async def test_out_of_office_pauses_instead_of_stopping(world: World) -> None:
    v = values("out_of_office", return_on=date(2026, 11, 30))
    await apply.apply_class(None, ORG, world.reply, v, "llm", None)
    assert world.o["stage"] == "contacted" and world.o["replied_at"] is None
    assert set(world.tasks.values()) == {"open"}
    # Back Monday 30 Nov, so follow-ups wait until Tuesday 1 Dec.
    assert world.due == {T1: date(2026, 12, 1), T2: date(2026, 12, 2)}
    assert world.events == [("follow_ups_paused", {"until": "2026-12-01", "tasks": 1})]


async def test_changing_to_out_of_office_reopens_what_it_stopped(world: World) -> None:
    await apply.apply_class(None, ORG, world.reply, values("interested"), "llm", None)
    assert set(world.tasks.values()) == {"stopped"}
    await apply.apply_class(
        None, ORG, dict(world.reply), values("out_of_office"), "consultant", uuid4()
    )
    assert set(world.tasks.values()) == {"open"}
    assert world.o["stage"] == "contacted" and world.o["replied_at"] is None
    assert world.reply["stopped_task_ids"] == []
    kinds = [k for k, _ in world.events]
    assert "follow_ups_resumed" in kinds


async def test_another_real_reply_keeps_it_replied(world: World) -> None:
    await apply.apply_class(None, ORG, world.reply, values("interested"), "llm", None)
    world.others = 1
    await apply.apply_class(
        None, ORG, dict(world.reply), values("out_of_office"), "consultant", None
    )
    assert world.o["replied_at"] is not None


async def test_unsubscribe_marks_the_contact_and_closes(world: World) -> None:
    await apply.apply_class(None, ORG, world.reply, values("unsubscribe"), "llm", None)
    assert world.unsubscribed and world.o["stage"] == "lost"


async def test_a_class_change_reapplies_from_the_stage_before(world: World) -> None:
    await apply.apply_class(
        None, ORG, world.reply, values("not_interested"), "llm", None
    )
    assert world.o["stage"] == "lost"
    await apply.apply_class(
        None, ORG, dict(world.reply), values("meeting"), "consultant", None
    )
    assert world.o["stage"] == "meeting"


async def test_won_is_never_changed_by_a_reply(world: World) -> None:
    world.o["stage"] = "won"
    await apply.apply_class(
        None, ORG, world.reply, values("not_interested"), "llm", None
    )
    assert world.o["stage"] == "won"
    assert not any(k == "stage_changed" for k, _ in world.events)
    assert world.reply["classified_at"] <= datetime.now(UTC)
