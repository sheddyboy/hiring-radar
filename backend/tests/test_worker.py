import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from app import cron, worker
from app.features.runs import demo, queries


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    log: list[tuple] = []

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        log.append(("event", kind, data))

    async def finish_run(conn, org_id, run_id, stats):
        log.append(("finish", stats))

    async def fail_run(conn, org_id, run_id, error):
        log.append(("fail", error))

    monkeypatch.setattr(worker, "emit_event", emit_event)
    monkeypatch.setattr(demo, "emit_event", emit_event)
    monkeypatch.setattr(demo, "STEP_SECONDS", 0)
    monkeypatch.setattr(queries, "finish_run", finish_run)
    monkeypatch.setattr(queries, "fail_run", fail_run)
    return log


def make_run(kind: str = "demo") -> dict:
    return {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "kind": kind}


async def test_demo_run_emits_progress_then_done(calls: list[tuple]) -> None:
    await worker.execute(None, make_run())
    assert [c[1] for c in calls] == [
        "started",
        "progress",
        "progress",
        "progress",
        "done",
        {"steps": 3},
    ]
    # The final event is written before the status, so streams never miss it.
    assert calls[-2] == ("event", "done", {"steps": 3})
    assert calls[-1] == ("finish", {"steps": 3})


async def test_failing_handler_marks_run_failed(
    calls: list[tuple], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(conn, run):
        raise RuntimeError("Exa timed out")

    monkeypatch.setitem(worker.RUN_HANDLERS, "boom", boom)
    await worker.execute(None, make_run("boom"))
    assert calls == [
        ("event", "started", None),
        ("event", "failed", {"error": "Exa timed out"}),
        ("fail", "Exa timed out"),
    ]


async def test_unknown_kind_fails_cleanly(calls: list[tuple]) -> None:
    await worker.execute(None, make_run("retired_kind"))
    assert calls[-1] == ("fail", "Unknown run kind: retired_kind")


async def test_heartbeat_beats_until_stop_then_removes_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log: list[tuple] = []
    stop = asyncio.Event()

    @asynccontextmanager
    async def open_conn():
        yield None

    async def beat_worker(conn, worker_id):
        log.append(("beat", worker_id))
        if len(log) == 2:
            stop.set()

    async def delete_worker(conn, worker_id):
        log.append(("delete", worker_id))

    monkeypatch.setattr(worker, "open_conn", open_conn)
    monkeypatch.setattr(queries, "beat_worker", beat_worker)
    monkeypatch.setattr(queries, "delete_worker", delete_worker)
    await worker.heartbeat("host:1", stop, 0)
    assert log == [("beat", "host:1"), ("beat", "host:1"), ("delete", "host:1")]


async def test_heartbeat_survives_a_failed_beat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop = asyncio.Event()
    attempts: list[int] = []

    @asynccontextmanager
    async def open_conn():
        yield None

    async def beat_worker(conn, worker_id):
        attempts.append(1)
        if len(attempts) == 1:
            raise ConnectionError("database restarting")
        stop.set()

    async def delete_worker(conn, worker_id):
        pass

    monkeypatch.setattr(worker, "open_conn", open_conn)
    monkeypatch.setattr(queries, "beat_worker", beat_worker)
    monkeypatch.setattr(queries, "delete_worker", delete_worker)
    await worker.heartbeat("host:1", stop, 0)
    assert len(attempts) == 2


async def test_schedule_loop_checks_then_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    stop = asyncio.Event()
    checks: list[object] = []

    @asynccontextmanager
    async def open_conn():
        yield None

    async def queue_due(conn, org_id=None):
        checks.append(org_id)
        if len(checks) == 1:
            raise ConnectionError("database restarting")
        stop.set()
        return {"discovery": {"queued": 1, "skipped": 0}}

    monkeypatch.setattr(worker, "open_conn", open_conn)
    monkeypatch.setattr(cron, "queue_due", queue_due)
    await worker.schedule_loop(stop, 0.001)
    # Every org, and a failed check doesn't stop the loop.
    assert checks == [None, None]


async def test_schedule_loop_off_at_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    async def queue_due(conn, org_id=None):
        raise AssertionError("should not check")

    monkeypatch.setattr(cron, "queue_due", queue_due)
    await worker.schedule_loop(asyncio.Event(), 0)


async def test_schedule_loop_off_when_schedules_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def queue_due(conn, org_id=None):
        raise AssertionError("should not check")

    monkeypatch.setattr(cron, "queue_due", queue_due)
    await worker.schedule_loop(asyncio.Event(), 0.001, enabled=False)


async def test_stop_loop_sweeps_the_workers_orgs_then_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.features.tasks import stops

    stop = asyncio.Event()
    sweeps: list[object] = []

    @asynccontextmanager
    async def open_conn():
        yield None

    async def sweep(conn, org_ids):
        sweeps.append(org_ids)
        if len(sweeps) == 1:
            raise ConnectionError("database restarting")
        stop.set()
        return 1

    monkeypatch.setattr(worker, "open_conn", open_conn)
    monkeypatch.setattr(stops, "sweep", sweep)
    await worker.stop_loop(stop, 0.001)
    # A failed sweep doesn't stop the loop; it is given the mode's org select.
    assert len(sweeps) == 2 and "organisations" in str(sweeps[0])


async def test_stop_loop_off_at_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.features.tasks import stops

    async def sweep(conn, org_ids):
        raise AssertionError("should not sweep")

    monkeypatch.setattr(stops, "sweep", sweep)
    await worker.stop_loop(asyncio.Event(), 0)
