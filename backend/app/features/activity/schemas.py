from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.features.runs.schemas import RunOut

# manual: never scheduled. no_companies: refresh waits for a monitored company.
# due: the next cron run queues it. scheduled: next_due_at is in the future.
# follows_projects: a company with no schedule of its own.
ScheduleState = Literal[
    "manual", "no_companies", "due", "scheduled", "follows_projects"
]


class WorkerOut(BaseModel):
    online: bool
    last_seen_at: datetime | None


class ActivityRunOut(RunOut):
    project_name: str


class ScheduleItemOut(BaseModel):
    # The effective frequency and time, and whether each is the org default.
    frequency: str
    run_time: str
    frequency_inherited: bool
    run_time_inherited: bool
    last_run_at: datetime | None
    next_due_at: datetime | None
    state: ScheduleState


class ProjectScheduleOut(BaseModel):
    project_id: UUID
    project_name: str
    discovery: ScheduleItemOut
    refresh: ScheduleItemOut
    # News signals: weekly, or manual when the refresh is manual.
    signals: ScheduleItemOut


class CompanyScheduleOut(BaseModel):
    # A company refreshed on its own schedule, on the org's run time.
    company_id: UUID
    company_name: str
    frequency: str
    run_time: str
    last_run_at: datetime | None
    next_due_at: datetime | None
    state: ScheduleState


class KindCountsOut(BaseModel):
    queued: int
    skipped: int


class ScheduleCheckOut(BaseModel):
    # skipped: due, but a run of that kind is already queued or running.
    # company_refresh: runs for companies on their own schedule.
    discovery: KindCountsOut
    refresh: KindCountsOut
    signals: KindCountsOut
    company_refresh: KindCountsOut


class CheckPreviewItemOut(BaseModel):
    # One run the check would queue; already_active ones it skips.
    project_id: UUID
    project_name: str
    kind: Literal["discovery", "refresh", "signals", "company_refresh"]
    companies: int | None
    already_active: bool
    exa_estimate: float


class CheckPreviewOut(BaseModel):
    # What POST /activity/schedule-check would queue now, and its Exa estimate
    # against what is left of the month (activity/check_preview.py).
    items: list[CheckPreviewItemOut]
    runs_to_queue: int
    exa_estimate: float
    month_spent: float
    monthly_cap: float


class CancelQueuedOut(BaseModel):
    cancelled: int


class ActivityOut(BaseModel):
    worker: WorkerOut
    # How often each worker queues due runs by itself; 0 means never.
    schedule_check_seconds: float
    # False: the worker queues no scheduled runs (SCHEDULES_ENABLED).
    schedules_enabled: bool
    active: list[ActivityRunOut]
    recent_failures: list[ActivityRunOut]
    last_system_run_at: datetime | None
    schedule: list[ProjectScheduleOut]
    company_schedule: list[CompanyScheduleOut]
