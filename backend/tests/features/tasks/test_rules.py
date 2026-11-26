from datetime import UTC, date, datetime

import pytest

from app.features.tasks.rules import MAX_TOUCHES, stop_reason
from app.features.tasks.schedule import (
    add_working_days,
    follow_up_dates,
    working_days_between,
)

CLEAR = {
    "company_name": "Northwind Pay",
    "unsubscribed": False,
    "replied": False,
    "company_replied": False,
    "blocking": None,
    "client": None,
    "stage": "open",
    "vacancy_status": "verified_live",
    "company_touches": 1,
}


def test_working_days_skip_weekends() -> None:
    friday = date(2026, 11, 27)
    assert add_working_days(friday, 1) == date(2026, 11, 30)
    assert add_working_days(friday, 3) == date(2026, 12, 2)
    assert add_working_days(date(2026, 11, 28), 1) == date(2026, 11, 30)  # Saturday
    assert add_working_days(friday, 0) == friday


def test_follow_ups_at_3_and_7_working_days_from_the_uk_send_date() -> None:
    # 23:30 UTC on Monday 30 Nov is still Monday in London (GMT).
    sent = datetime(2026, 11, 30, 23, 30, tzinfo=UTC)
    assert follow_up_dates(sent) == [(1, date(2026, 12, 3)), (2, date(2026, 12, 9))]
    # 23:30 UTC on 30 June is 1 July in London (BST).
    summer = datetime(2026, 6, 30, 23, 30, tzinfo=UTC)
    assert follow_up_dates(summer)[0] == (1, date(2026, 7, 6))


def test_nothing_stops_a_clear_opportunity() -> None:
    assert stop_reason(CLEAR) is None


@pytest.mark.parametrize(
    ("change", "code", "text"),
    [
        ({"unsubscribed": True}, "unsubscribed", "not to be emailed"),
        ({"replied": True}, "replied", "They replied"),
        ({"company_replied": True}, "company_replied", "Someone at Northwind Pay"),
        ({"blocking": "do_not_contact"}, "do_not_contact", "do-not-contact"),
        ({"blocking": "restricted"}, "restricted", "restricted"),
        ({"client": "client"}, "client", "Northwind Pay is now a client"),
        ({"client": "live_assignment"}, "live_assignment", "live assignment"),
        ({"stage": "won"}, "opportunity_closed", "won"),
        ({"stage": "lost"}, "opportunity_closed", "lost"),
        ({"vacancy_status": "closed"}, "role_closed", "closed"),
        ({"company_touches": MAX_TOUCHES}, "touch_limit", "3 emails in 30 days"),
    ],
)
def test_each_rule_says_why(change: dict, code: str, text: str) -> None:
    got = stop_reason(CLEAR | change)
    assert got is not None and got[0] == code and text in got[1]


def test_first_match_wins_and_details_name_no_person() -> None:
    state = CLEAR | {"unsubscribed": True, "replied": True, "stage": "lost"}
    assert stop_reason(state)[0] == "unsubscribed"
    assert stop_reason(CLEAR | {"replied": True, "client": "client"})[0] == "replied"
    assert stop_reason(CLEAR | {"company_touches": MAX_TOUCHES - 1}) is None
    # A news-led opportunity has no vacancy status and is not "closed".
    assert stop_reason(CLEAR | {"vacancy_status": None}) is None


def test_working_days_backwards_for_the_seed() -> None:
    wednesday = date(2026, 11, 25)
    assert add_working_days(wednesday, -4) == date(2026, 11, 19)
    assert add_working_days(date(2026, 11, 30), -1) == date(2026, 11, 27)  # Monday
    assert add_working_days(date(2026, 11, 29), -1) == date(2026, 11, 27)  # Sunday


def test_working_days_between() -> None:
    assert working_days_between(date(2026, 11, 24), date(2026, 11, 30)) == 4
    assert working_days_between(date(2026, 11, 27), date(2026, 11, 30)) == 1
    assert working_days_between(date(2026, 11, 30), date(2026, 11, 27)) == 0
