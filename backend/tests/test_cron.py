from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app import cron
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries

# Monday 9 Nov 2026, 12:00 UK time.
NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)


def project(**overrides: object) -> dict:
    base = {
        "id": uuid4(),
        "org_id": uuid4(),
        "search_frequency": "default",
        "refresh_frequency": "default",
        "run_time": "default",
        "org_discovery_frequency": "daily",
        "org_refresh_frequency": "daily",
        "org_run_time": "07:00",
        "org_weekly_day": 0,
        "monitors_companies": True,
        # Ran after today's 07:00 slot, so not due.
        "last_discovery_at": NOW - timedelta(hours=1),
        "last_refresh_at": NOW - timedelta(hours=1),
        "last_signals_at": NOW - timedelta(hours=1),
    }
    return base | overrides


@pytest.fixture
def created(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    log: list[tuple] = []

    async def create_run(
        conn, org_id: UUID, project_id: UUID, created_by, kind: str, payload: dict
    ) -> dict | None:
        log.append((org_id, project_id, created_by, kind, payload))
        return None if payload.get("busy") else {"id": uuid4()}

    monkeypatch.setattr(run_queries, "create_run", create_run)
    return log


def serve(
    monkeypatch: pytest.MonkeyPatch,
    projects: list[dict],
    seen: list,
    companies: list[dict] | None = None,
) -> None:
    async def list_project_schedules(conn, org_id=None) -> list[dict]:
        seen.append(org_id)
        return projects

    async def list_company_schedules(conn, org_id=None) -> list[dict]:
        seen.append(org_id)
        return companies or []

    monkeypatch.setattr(
        schedule_queries, "list_project_schedules", list_project_schedules
    )
    monkeypatch.setattr(
        schedule_queries, "list_company_schedules", list_company_schedules
    )


def company(**overrides: object) -> dict:
    base = {
        "id": uuid4(),
        "org_id": uuid4(),
        "name": "Sokin",
        "refresh_frequency": "every_2_hours",
        # 12:00 is a 2-hour slot from 07:00 (07, 09, 11, 13...): last refreshed
        # before 11:00 makes it due.
        "last_refreshed_at": NOW - timedelta(hours=3),
        "last_company_run_at": None,
        "org_run_time": "07:00",
        "org_weekly_day": 0,
        "host_project_id": uuid4(),
    }
    return base | overrides


async def test_queues_only_what_is_due(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    stale = project(last_refresh_at=NOW - timedelta(days=1))
    never = project(last_discovery_at=None)
    manual = project(search_frequency="manual", last_discovery_at=None)
    idle = project(monitors_companies=False, last_refresh_at=None)
    serve(monkeypatch, [project(), stale, never, manual, idle], [])

    counts = await cron.queue_due(None, now=NOW)
    assert counts == {
        "discovery": {"queued": 1, "skipped": 0},
        "refresh": {"queued": 1, "skipped": 0},
        "signals": {"queued": 0, "skipped": 0},
        "company_refresh": {"queued": 0, "skipped": 0},
    }
    # Each run is a system run under its own project's org; discovery is
    # marked scheduled, so it asks Exa for exa_scheduled_count at most.
    assert created == [
        (stale["org_id"], stale["id"], None, "refresh", {}),
        (never["org_id"], never["id"], None, "discovery", {"scheduled": True}),
    ]


async def test_due_but_already_active_is_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        return None

    monkeypatch.setattr(run_queries, "create_run", create_run)
    serve(monkeypatch, [project(last_discovery_at=None)], [])
    counts = await cron.queue_due(None, now=NOW)
    assert counts["discovery"] == {"queued": 0, "skipped": 1}


async def test_every_4_hours_refresh_is_due_after_each_slot(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    # Slots 07:00, 11:00, 15:00: a refresh at 10:00 is due again from 11:00.
    p = project(
        refresh_frequency="every_4_hours", last_refresh_at=NOW - timedelta(hours=2)
    )
    serve(monkeypatch, [p], [])
    counts = await cron.queue_due(None, now=NOW)
    assert counts["refresh"]["queued"] == 1


async def test_signals_run_weekly_for_projects_that_monitor_companies(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    # Monday is the org's weekly day: a check last Monday is due again after
    # today's 07:00 slot; one this morning, an idle project and a project whose
    # refresh is manual are not.
    last_week = project(last_signals_at=NOW - timedelta(days=7))
    today = project(last_signals_at=NOW - timedelta(hours=1))
    idle = project(monitors_companies=False, last_signals_at=None)
    manual = project(refresh_frequency="manual", last_signals_at=None)
    serve(monkeypatch, [last_week, today, idle, manual], [])
    counts = await cron.queue_due(None, now=NOW)
    assert counts["signals"] == {"queued": 1, "skipped": 0}
    assert (last_week["org_id"], last_week["id"], None, "signals", {}) in created


async def test_signals_wait_for_the_weekly_day(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    # Checked on Tuesday last week; with Friday as the weekly day, the latest
    # slot was last Friday, after it, so it is due.
    p = project(org_weekly_day=4, last_signals_at=NOW - timedelta(days=6))
    q = project(org_weekly_day=4, last_signals_at=NOW - timedelta(days=2))
    serve(monkeypatch, [p, q], [])
    counts = await cron.queue_due(None, now=NOW)
    assert counts["signals"] == {"queued": 1, "skipped": 0}


async def test_passes_the_org_through(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    seen: list = []
    org_id = uuid4()
    serve(monkeypatch, [], seen)
    await cron.queue_due(None, org_id)
    await cron.queue_due(None)
    # Projects, then companies, for each call.
    assert seen == [org_id, org_id, None, None]


async def test_due_companies_share_a_run_on_their_host_project(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    org, host = uuid4(), uuid4()
    sokin = company(org_id=org, host_project_id=host)
    plum = company(org_id=org, host_project_id=host, name="Plum")
    other = company(name="Elsewhere")
    serve(monkeypatch, [], [], [sokin, plum, other])

    counts = await cron.queue_due_companies(None, now=NOW)
    assert counts == {"queued": 2, "skipped": 0}
    assert created == [
        (
            org,
            host,
            None,
            "refresh",
            {"company_ids": [str(sokin["id"]), str(plum["id"])]},
        ),
        (
            other["org_id"],
            other["host_project_id"],
            None,
            "refresh",
            {"company_ids": [str(other["id"])]},
        ),
    ]


async def test_companies_not_due_queue_nothing(
    monkeypatch: pytest.MonkeyPatch, created: list[tuple]
) -> None:
    fresh = company(last_refreshed_at=NOW - timedelta(minutes=30))
    # A run for it started after the latest slot but has not reached it yet.
    tried = company(
        last_refreshed_at=NOW - timedelta(hours=5),
        last_company_run_at=NOW - timedelta(minutes=10),
    )
    follows = company(refresh_frequency="default", last_refreshed_at=None)
    serve(monkeypatch, [], [], [fresh, tried, follows])

    assert await cron.queue_due_companies(None, now=NOW) == {
        "queued": 0,
        "skipped": 0,
    }
    assert created == []


async def test_company_whose_host_refresh_is_active_is_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        return None

    monkeypatch.setattr(run_queries, "create_run", create_run)
    serve(monkeypatch, [], [], [company()])
    counts = await cron.queue_due(None, now=NOW)
    assert counts["company_refresh"] == {"queued": 0, "skipped": 1}


async def test_describe_names_company_refreshes() -> None:
    counts = {
        "discovery": {"queued": 0, "skipped": 0},
        "refresh": {"queued": 1, "skipped": 0},
        "company_refresh": {"queued": 2, "skipped": 1},
    }
    assert cron.describe(counts).endswith("2 company refresh queued (1 already active)")
