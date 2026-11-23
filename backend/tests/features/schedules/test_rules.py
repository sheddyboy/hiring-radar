from datetime import UTC, datetime, timedelta

from app.features.schedules import rules

# Monday 9 Nov 2026, 12:00 UK time (GMT, so UTC too).
NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def uk(*args: int) -> datetime:
    return datetime(*args, tzinfo=rules.TZ)


def test_daily_latest_and_next_slot() -> None:
    assert rules.latest_slot("daily", "07:00", 0, NOW) == uk(2026, 11, 9, 7)
    assert rules.next_slot("daily", "07:00", 0, NOW) == uk(2026, 11, 10, 7)


def test_daily_before_todays_time_uses_yesterday() -> None:
    early = datetime(2026, 11, 9, 6, 0, tzinfo=UTC)
    assert rules.latest_slot("daily", "07:00", 0, early) == uk(2026, 11, 8, 7)
    assert rules.next_slot("daily", "07:00", 0, early) == uk(2026, 11, 9, 7)


def test_every_4_hours_counts_from_the_run_time() -> None:
    assert rules.latest_slot("every_4_hours", "07:00", 0, NOW) == uk(2026, 11, 9, 11)
    assert rules.next_slot("every_4_hours", "07:00", 0, NOW) == uk(2026, 11, 9, 15)


def test_every_12_hours_wraps_past_midnight() -> None:
    late = datetime(2026, 11, 9, 23, 30, tzinfo=UTC)
    assert rules.latest_slot("every_12_hours", "07:30", 0, late) == uk(
        2026, 11, 9, 19, 30
    )
    assert rules.next_slot("every_12_hours", "07:30", 0, late) == uk(
        2026, 11, 10, 7, 30
    )


def test_weekly_uses_the_weekly_day() -> None:
    # Wednesday = 2: last Wednesday 4 Nov, next 11 Nov.
    assert rules.latest_slot("weekly", "07:00", 2, NOW) == uk(2026, 11, 4, 7)
    assert rules.next_slot("weekly", "07:00", 2, NOW) == uk(2026, 11, 11, 7)
    # Monday = 0, today at 07:00 has passed.
    assert rules.latest_slot("weekly", "07:00", 0, NOW) == uk(2026, 11, 9, 7)
    assert rules.next_slot("weekly", "07:00", 0, NOW) == uk(2026, 11, 16, 7)


def test_slots_stay_at_uk_wall_clock_time_across_the_clock_change() -> None:
    # Clocks go forward on 29 Mar 2026: 07:00 UK is 07:00 UTC before, 06:00 after.
    before = rules.latest_slot(
        "daily", "07:00", 0, datetime(2026, 3, 28, 12, tzinfo=UTC)
    )
    after = rules.latest_slot(
        "daily", "07:00", 0, datetime(2026, 3, 30, 12, tzinfo=UTC)
    )
    assert before == datetime(2026, 3, 28, 7, tzinfo=UTC)
    assert after == datetime(2026, 3, 30, 6, tzinfo=UTC)


def test_never_run_is_due_at_once() -> None:
    assert rules.due_state("daily", "07:00", 0, None, NOW) == ("due", None)


def test_run_before_the_latest_slot_is_due_from_that_slot() -> None:
    last = uk(2026, 11, 8, 6, 50)
    assert rules.due_state("daily", "07:00", 0, last, NOW) == (
        "due",
        uk(2026, 11, 9, 7),
    )


def test_moving_the_time_later_never_runs_twice_in_a_day() -> None:
    # Ran at 06:50 for a 07:00 schedule moved to 11:00: the 11:00 slot waits
    # until 12 hours after the last run.
    last = uk(2026, 11, 9, 6, 50)
    assert rules.due_state("daily", "11:00", 0, last, NOW) == (
        "scheduled",
        uk(2026, 11, 9, 18, 50),
    )


def test_next_time_shown_before_a_moved_slot_includes_the_wait() -> None:
    # Ran at 11:50; the time moves to 12:30 (still ahead). It is next due at
    # 23:50, not 12:30, and the page says so before 12:30 arrives.
    last = uk(2026, 11, 9, 11, 50)
    assert rules.due_state("daily", "12:30", 0, last, NOW) == (
        "scheduled",
        uk(2026, 11, 9, 23, 50),
    )


def test_every_4_hours_waits_two_hours_after_a_run() -> None:
    # The 11:00 slot was missed by a run at 10:30: due from 12:30.
    last = uk(2026, 11, 9, 10, 30)
    assert rules.due_state("every_4_hours", "07:00", 0, last, NOW) == (
        "scheduled",
        uk(2026, 11, 9, 12, 30),
    )


def test_run_since_the_latest_slot_waits_for_the_next() -> None:
    last = uk(2026, 11, 9, 8)
    assert rules.due_state("daily", "07:00", 0, last, NOW) == (
        "scheduled",
        uk(2026, 11, 10, 7),
    )


def test_manual_and_no_companies_are_never_due() -> None:
    assert rules.due_state("manual", "07:00", 0, None, NOW) == ("manual", None)
    assert rules.due_state("daily", "07:00", 0, None, NOW, scheduled=False) == (
        "no_companies",
        None,
    )


def row(**overrides: object) -> dict:
    base = {
        "search_frequency": "default",
        "refresh_frequency": "default",
        "run_time": "default",
        "org_discovery_frequency": "daily",
        "org_refresh_frequency": "every_4_hours",
        "org_run_time": "07:00",
        "org_weekly_day": 0,
        "monitors_companies": True,
        "last_discovery_at": NOW - timedelta(hours=1),
        "last_refresh_at": None,
        "last_signals_at": None,
    }
    return base | overrides


def test_schedule_for_inherits_the_org_settings() -> None:
    discovery = rules.schedule_for(row(), "discovery", NOW)
    assert discovery["frequency"] == "daily"
    assert discovery["run_time"] == "07:00"
    assert discovery["frequency_inherited"] and discovery["run_time_inherited"]
    assert discovery["state"] == "scheduled"
    refresh = rules.schedule_for(row(), "refresh", NOW)
    assert (refresh["frequency"], refresh["state"]) == ("every_4_hours", "due")


def test_schedule_for_uses_the_projects_own_values() -> None:
    item = rules.schedule_for(
        row(search_frequency="weekly", run_time="09:15"), "discovery", NOW
    )
    assert (item["frequency"], item["run_time"]) == ("weekly", "09:15")
    assert not item["frequency_inherited"] and not item["run_time_inherited"]


def test_refresh_needs_a_monitored_company() -> None:
    item = rules.schedule_for(row(monitors_companies=False), "refresh", NOW)
    assert item["state"] == "no_companies"


def test_every_2_hours_counts_from_the_run_time() -> None:
    assert rules.latest_slot("every_2_hours", "07:00", 0, NOW) == uk(2026, 11, 9, 11)
    assert rules.next_slot("every_2_hours", "07:00", 0, NOW) == uk(2026, 11, 9, 13)


def company_row(**overrides: object) -> dict:
    base = {
        "refresh_frequency": "every_2_hours",
        "last_refreshed_at": None,
        "last_company_run_at": None,
        "org_run_time": "07:00",
        "org_weekly_day": 0,
    }
    return base | overrides


def test_company_following_its_projects_has_no_schedule_of_its_own() -> None:
    row = company_row(refresh_frequency="default", last_refreshed_at=NOW)
    schedule = rules.company_schedule_for(row, NOW)
    assert schedule["state"] == "follows_projects"
    assert schedule["next_due_at"] is None
    assert schedule["last_run_at"] == NOW


def test_company_never_refreshed_is_due() -> None:
    assert rules.company_schedule_for(company_row(), NOW)["state"] == "due"


def test_company_due_counts_from_its_last_refresh() -> None:
    before_slot = company_row(last_refreshed_at=uk(2026, 11, 9, 10))
    after_slot = company_row(last_refreshed_at=uk(2026, 11, 9, 11, 30))
    assert rules.company_schedule_for(before_slot, NOW)["state"] == "due"
    scheduled = rules.company_schedule_for(after_slot, NOW)
    assert scheduled["state"] == "scheduled"
    assert scheduled["next_due_at"] == uk(2026, 11, 9, 13)


def test_company_run_that_never_reached_it_still_counts() -> None:
    # A run named it after the 11:00 slot but failed before refreshing it, so
    # it waits for the next slot instead of being queued every check.
    row = company_row(
        last_refreshed_at=uk(2026, 11, 9, 8),
        last_company_run_at=uk(2026, 11, 9, 11, 15),
    )
    assert rules.company_schedule_for(row, NOW)["state"] == "scheduled"


def test_up_to_date_only_on_its_own_schedule_since_its_latest_slot() -> None:
    fresh = {
        "refresh_frequency": "every_2_hours",
        "last_refreshed_at": uk(2026, 11, 9, 11, 5),
    }
    stale = {
        "refresh_frequency": "every_2_hours",
        "last_refreshed_at": uk(2026, 11, 9, 10),
    }
    follows = {"refresh_frequency": "default", "last_refreshed_at": NOW}
    never = {"refresh_frequency": "daily", "last_refreshed_at": None}
    assert rules.up_to_date(fresh, "07:00", 0, NOW)
    assert not rules.up_to_date(stale, "07:00", 0, NOW)
    assert not rules.up_to_date(follows, "07:00", 0, NOW)
    assert not rules.up_to_date(never, "07:00", 0, NOW)


def test_signals_are_weekly_unless_refresh_is_manual() -> None:
    weekly = rules.schedule_for(row(), "signals", NOW)
    assert weekly["frequency"] == "weekly" and not weekly["frequency_inherited"]
    assert weekly["state"] == "due"  # never checked
    org_manual = rules.schedule_for(row(org_refresh_frequency="manual"), "signals", NOW)
    assert org_manual["state"] == "manual" and org_manual["frequency_inherited"]
    own_manual = rules.schedule_for(row(refresh_frequency="manual"), "signals", NOW)
    assert own_manual["state"] == "manual" and not own_manual["frequency_inherited"]
    idle = rules.schedule_for(row(monitors_companies=False), "signals", NOW)
    assert idle["state"] == "no_companies"
