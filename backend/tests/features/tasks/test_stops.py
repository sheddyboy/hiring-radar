from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.features.contacts import queries as contact_queries
from app.features.exclusions import queries as exclusion_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.tasks import queries, sequence, stops

ORG = uuid4()
OPP = uuid4()
CONTACT = uuid4()


class World:
    def __init__(self) -> None:
        self.o = {
            "id": OPP,
            "company_id": uuid4(),
            "company_name": "Northwind Pay",
            "company_domain": "northwindpay.example",
            "contact_id": CONTACT,
            "stage": "open",
            "vacancy_status": "verified_live",
            "replied_at": None,
        }
        self.unsubscribed_at = None
        self.exclusion: dict[tuple, str] = {}
        self.touches = 0
        self.company_replied = False
        self.open_tasks = 2
        self.stopped: list[tuple] = []
        self.events: list[tuple] = []
        self.inserted: list = []
        self.updated: list = []
        self.task = {"id": uuid4(), "step": 1}


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    async def get_contact(conn, org_id, cid):
        return {"id": cid, "unsubscribed_at": w.unsubscribed_at}

    async def blocking_exclusion(conn, org_id, domain, name, categories):
        return w.exclusion.get(categories)

    async def company_replied(conn, org_id, company_id, opportunity_id, since):
        return w.company_replied

    async def company_touches(conn, org_id, company_id, since):
        return w.touches

    async def stop_open_tasks(conn, org_id, opportunity_id, reason, detail):
        n, w.open_tasks = w.open_tasks, 0
        w.stopped.append((reason, detail))
        return n

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        w.events.append((kind, data))

    async def with_open(conn, org_ids):
        return [(ORG, OPP)] if ORG in org_ids else []

    async def get_opportunity(conn, org_id, opportunity_id):
        return dict(w.o)

    async def update_opportunity(conn, org_id, opportunity_id, values):
        w.o |= values

    async def insert_follow_ups(conn, org_id, opportunity_id, dates):
        new = [d for d in dates if d not in w.inserted]
        w.inserted += new
        return len(new)

    async def get_task(conn, org_id, task_id):
        return w.task

    async def update_task(conn, org_id, task_id, values):
        w.updated.append(values)

    monkeypatch.setattr(contact_queries, "get_contact", get_contact)
    monkeypatch.setattr(exclusion_queries, "blocking_exclusion", blocking_exclusion)
    monkeypatch.setattr(queries, "company_replied", company_replied)
    monkeypatch.setattr(queries, "company_touches", company_touches)
    monkeypatch.setattr(queries, "stop_open_tasks", stop_open_tasks)
    monkeypatch.setattr(queries, "opportunities_with_open_tasks", with_open)
    monkeypatch.setattr(queries, "insert_follow_ups", insert_follow_ups)
    monkeypatch.setattr(queries, "get_task", get_task)
    monkeypatch.setattr(queries, "update_task", update_task)
    monkeypatch.setattr(opportunity_queries, "add_event", add_event)
    monkeypatch.setattr(opportunity_queries, "get_opportunity", get_opportunity)
    monkeypatch.setattr(opportunity_queries, "update_opportunity", update_opportunity)
    return w


async def test_nothing_to_stop(world: World) -> None:
    assert await stops.apply_stops(None, ORG, world.o) is None
    assert world.stopped == [] and world.events == []


async def test_a_reply_stops_open_tasks_with_one_event(world: World) -> None:
    world.o["replied_at"] = datetime.now(UTC)
    assert await stops.apply_stops(None, ORG, world.o) == ("replied", "They replied")
    assert world.events == [
        (
            "follow_ups_stopped",
            {"reason": "replied", "detail": "They replied", "tasks": 2},
        )
    ]
    # Running again finds nothing open: no second event.
    await stops.apply_stops(None, ORG, world.o)
    assert len(world.events) == 1


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        (lambda w: setattr(w, "unsubscribed_at", datetime.now(UTC)), "unsubscribed"),
        (lambda w: setattr(w, "company_replied", True), "company_replied"),
        (
            lambda w: w.exclusion.update(
                {("do_not_contact", "restricted"): "restricted"}
            ),
            "restricted",
        ),
        (
            lambda w: w.exclusion.update({stops.CLIENT: "client"}),
            "client",
        ),
        (lambda w: w.o.update(vacancy_status="closed"), "role_closed"),
        (lambda w: setattr(w, "touches", 3), "touch_limit"),
    ],
)
async def test_state_comes_from_the_database(world: World, setup, code: str) -> None:
    setup(world)
    reason = await stops.apply_stops(None, ORG, world.o)
    assert reason[0] == code and world.stopped[0][0] == code


async def test_the_sweep_covers_only_the_orgs_given(world: World) -> None:
    world.o["stage"] = "lost"
    assert await stops.sweep(None, [uuid4()]) == 0
    assert await stops.sweep(None, [ORG]) == 1
    assert world.stopped == [("opportunity_closed", "The opportunity is lost")]


async def test_a_sent_first_email_schedules_two_follow_ups_once(world: World) -> None:
    sent = datetime(2026, 11, 20, 10, tzinfo=UTC)  # a Friday
    msg = {"kind": "first_touch"}
    await sequence.after_send(None, ORG, msg, OPP, sent, None)
    await sequence.after_send(None, ORG, msg, OPP, sent, None)
    assert world.inserted == [(1, date(2026, 11, 25)), (2, date(2026, 12, 1))]
    assert world.events == [
        ("stage_changed", {"before": "open", "after": "contacted"}),
        ("follow_ups_scheduled", {"due": ["2026-11-25", "2026-12-01"]}),
    ]
    assert world.o["stage"] == "contacted"


async def test_a_sent_follow_up_completes_its_task(world: World) -> None:
    sent, actor = datetime.now(UTC), uuid4()
    msg = {"kind": "follow_up", "task_id": world.task["id"]}
    await sequence.after_send(None, ORG, msg, OPP, sent, actor)
    assert world.updated == [{"status": "done", "done_at": sent, "done_by": actor}]
    assert world.events == []
    world.task["step"] = 2
    await sequence.after_send(None, ORG, msg, OPP, sent, actor)
    assert world.events == [("follow_ups_finished", {})]
