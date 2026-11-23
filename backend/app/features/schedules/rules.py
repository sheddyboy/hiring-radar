"""Schedule rules shared by the scheduler (app.cron) and the Activity page.

A schedule is a frequency, a time of day and, for weekly, a day, all in UK time.
Its slots are the moments a run should start: daily at the time, weekly on the
day at the time, or every 4 or 12 hours counted from the time. A project is due
when it has no run of that kind, by anyone and of any status, since its latest
slot, so a failed run retries at the next slot and a consultant's run counts.
A project that has never run is due at once. It also waits at least half its
interval after its last run, so moving the run time later in the day never runs
it twice that day.

News signals run weekly on the org's weekly day at the project's run time, for
projects that monitor companies and whose refresh is not manual.

A company can have its own refresh frequency on the org's run time, so a priority
account is refreshed more often than its projects; 'default' follows them.
"""

from datetime import datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/London")
DEFAULT = "default"  # A project value that means "use the org's setting".
MANUAL = "manual"

DISCOVERY_FREQUENCIES = ("daily", "weekly", MANUAL)
# Discovery costs LLM calls, so it is never more often than daily.
REFRESH_FREQUENCIES = ("every_4_hours", "every_12_hours", "daily", "weekly", MANUAL)
# A single company's own schedule; every 2 hours is for companies only.
COMPANY_REFRESH_FREQUENCIES = (
    "every_2_hours",
    "every_4_hours",
    "every_12_hours",
    "daily",
)
EVERY_HOURS = {"every_2_hours": 2, "every_4_hours": 4, "every_12_hours": 12}
INTERVAL_HOURS = {**EVERY_HOURS, "daily": 24, "weekly": 24 * 7}

# What an org uses until an admin saves its own settings. weekly_day: Monday = 0.
ORG_DEFAULTS: dict[str, Any] = {
    # Weekly since slice 26e: each discovery run costs Exa credits.
    "discovery_frequency": "weekly",
    "refresh_frequency": "daily",
    "run_time": "07:00",
    "weekly_day": 0,
}

Kind = Literal["discovery", "refresh", "signals"]
State = Literal["manual", "no_companies", "due", "scheduled", "follows_projects"]
# Project column and org setting (prefixed org_ in a schedule row) holding each
# kind's frequency.
FREQUENCY_FIELDS = {
    "discovery": ("search_frequency", "org_discovery_frequency"),
    "refresh": ("refresh_frequency", "org_refresh_frequency"),
}


def effective(value: str, org_value: str) -> str:
    return org_value if value == DEFAULT else value


def parse_time(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def times_of_day(frequency: str, run_time: str) -> list[time]:
    start = parse_time(run_time)
    step = EVERY_HOURS.get(frequency, 24)
    return [time((start.hour + h) % 24, start.minute) for h in range(0, 24, step)]


def slots_around(
    frequency: str, run_time: str, weekly_day: int, now: datetime
) -> list[datetime]:
    # Every slot from 8 days before today to 8 days after, enough for weekly. Built
    # from UK dates and wall-clock times, so they stay put when clocks change.
    today = now.astimezone(TZ).date()
    days = [today + timedelta(days=offset) for offset in range(-8, 9)]
    if frequency == "weekly":
        days = [d for d in days if d.weekday() == weekly_day]
    return sorted(
        datetime.combine(d, t, tzinfo=TZ)
        for d in days
        for t in times_of_day(frequency, run_time)
    )


def latest_slot(
    frequency: str, run_time: str, weekly_day: int, now: datetime
) -> datetime:
    return max(
        s for s in slots_around(frequency, run_time, weekly_day, now) if s <= now
    )


def next_slot(
    frequency: str, run_time: str, weekly_day: int, now: datetime
) -> datetime:
    return min(s for s in slots_around(frequency, run_time, weekly_day, now) if s > now)


def due_state(
    frequency: str,
    run_time: str,
    weekly_day: int,
    last_run_at: datetime | None,
    now: datetime,
    scheduled: bool = True,
) -> tuple[State, datetime | None]:
    # The state and when it is next due (the slot it became due at, if due).
    if frequency == MANUAL:
        return "manual", None
    if not scheduled:
        return "no_companies", None
    if last_run_at is None:
        return "due", None
    # Never sooner than half an interval after the last run.
    earliest = last_run_at + timedelta(hours=INTERVAL_HOURS[frequency] / 2)
    latest = latest_slot(frequency, run_time, weekly_day, now)
    if last_run_at >= latest:
        upcoming = next_slot(frequency, run_time, weekly_day, now)
        return "scheduled", max(upcoming, earliest)
    due_at = max(latest, earliest)
    return ("due" if due_at <= now else "scheduled"), due_at


def signals_frequency(row: dict[str, Any]) -> tuple[str, bool]:
    # News signals run weekly with no setting of their own, and never for a
    # project whose vacancy refresh is manual, since nobody is watching it.
    refresh = effective(row["refresh_frequency"], row["org_refresh_frequency"])
    if refresh == MANUAL:
        return MANUAL, row["refresh_frequency"] == DEFAULT
    return "weekly", False


def schedule_for(row: dict[str, Any], kind: Kind, now: datetime) -> dict[str, Any]:
    # One project's schedule for a kind, from a list_project_schedules row:
    # its own values where set, else the org's, and what that makes it now.
    if kind == "signals":
        frequency, inherited = signals_frequency(row)
    else:
        project_field, org_field = FREQUENCY_FIELDS[kind]
        frequency = effective(row[project_field], row[org_field])
        inherited = row[project_field] == DEFAULT
    run_time = effective(row["run_time"], row["org_run_time"])
    last_run_at = row[f"last_{kind}_at"]
    scheduled = kind == "discovery" or row["monitors_companies"]
    state, next_due_at = due_state(
        frequency, run_time, row["org_weekly_day"], last_run_at, now, scheduled
    )
    return {
        "frequency": frequency,
        "run_time": run_time,
        "frequency_inherited": inherited,
        "run_time_inherited": row["run_time"] == DEFAULT,
        "last_run_at": last_run_at,
        "next_due_at": next_due_at,
        "state": state,
    }


def company_schedule_for(row: dict[str, Any], now: datetime) -> dict[str, Any]:
    # A company's own refresh schedule, from a row with refresh_frequency,
    # last_refreshed_at, last_company_run_at and the org's run time and weekly
    # day. Due counts from the later of its last refresh and its last own run,
    # so a run that failed before reaching it waits for the next slot.
    frequency = row["refresh_frequency"]
    last_refreshed_at = row["last_refreshed_at"]
    if frequency == DEFAULT:
        return {
            "frequency": frequency,
            "run_time": row["org_run_time"],
            "last_run_at": last_refreshed_at,
            "next_due_at": None,
            "state": "follows_projects",
        }
    tried = [t for t in (last_refreshed_at, row["last_company_run_at"]) if t]
    state, next_due_at = due_state(
        frequency,
        row["org_run_time"],
        row["org_weekly_day"],
        max(tried) if tried else None,
        now,
    )
    return {
        "frequency": frequency,
        "run_time": row["org_run_time"],
        "last_run_at": last_refreshed_at,
        "next_due_at": next_due_at,
        "state": state,
    }


def up_to_date(
    company: dict[str, Any], run_time: str, weekly_day: int, now: datetime
) -> bool:
    # A company on its own schedule that a refresh already reached since its
    # latest slot, so a project refresh can skip it.
    frequency = company["refresh_frequency"]
    last_refreshed_at = company["last_refreshed_at"]
    if frequency == DEFAULT or last_refreshed_at is None:
        return False
    return last_refreshed_at >= latest_slot(frequency, run_time, weekly_day, now)
