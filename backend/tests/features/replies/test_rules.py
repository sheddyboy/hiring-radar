from datetime import date

import pytest

from app.features.replies.checks import checked_class, checked_role
from app.features.replies.effects import new_stage, resume_on, shifted_dues
from app.features.replies.shapes import ReplyClass

TODAY = date(2026, 11, 25)  # a Wednesday


def answer(**kw) -> ReplyClass:
    base = {
        "reply_class": "meeting",
        "confidence": "high",
        "reason": "They propose a call next Tuesday.",
        "next_step": "Confirm the time and prepare the candidate brief.",
    }
    return ReplyClass(**(base | kw))


@pytest.mark.parametrize(
    ("cls", "before", "after"),
    [
        ("interested", "contacted", "engaged"),
        ("meeting", "contacted", "meeting"),
        ("referral", "open", "engaged"),
        ("not_now", "contacted", "nurture"),
        ("not_interested", "contacted", "lost"),
        ("unsubscribe", "engaged", "lost"),
        ("out_of_office", "contacted", "contacted"),
        ("meeting", "won", "won"),
        ("interested", "lost", "lost"),
    ],
)
def test_the_stage_follows_the_class_but_never_undoes_won_or_lost(
    cls: str, before: str, after: str
) -> None:
    assert new_stage(cls, before) == after


def test_out_of_office_resumes_the_working_day_after_return() -> None:
    assert resume_on(date(2026, 11, 27), TODAY) == date(2026, 11, 30)  # Fri -> Mon
    assert resume_on(None, TODAY) == date(2026, 12, 2)  # 5 working days


def test_a_good_answer_is_kept() -> None:
    values = checked_class(answer(), TODAY)
    assert values["class"] == "meeting" and values["return_on"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"reason": ""},
        {"next_step": "Email tamsin@northwindpay.example to confirm."},
        {"reason": "See https://northwindpay.example/careers"},
        {"next_step": "Call +44 20 7946 0958 tomorrow."},
        {"reason": "x" * 301},
    ],
)
def test_unusable_answers_are_dropped(change: dict) -> None:
    assert checked_class(answer(**change), TODAY) is None


def test_return_dates_must_be_soon_and_only_for_out_of_office() -> None:
    ooo = answer(reply_class="out_of_office", return_on="2026-12-02")
    assert checked_class(ooo, TODAY)["return_on"] == date(2026, 12, 2)
    for bad in ("2026-11-20", "2027-03-01", "next week"):
        got = checked_class(answer(reply_class="out_of_office", return_on=bad), TODAY)
        assert got is not None and got["return_on"] is None
    assert checked_class(answer(return_on="2026-12-02"), TODAY)["return_on"] is None


def test_a_referral_role_is_a_title_never_a_name() -> None:
    assert checked_role("CFO") == "CFO"
    assert checked_role("Head of Talent") == "Head of Talent"
    assert checked_role("Hector Vallance") is None
    assert checked_role("hector@northwindpay.example") is None
    ref = answer(reply_class="referral", referral_role="Chair of the Board")
    assert checked_class(ref, TODAY)["referral_role"] == "Chair of the Board"


def test_a_pause_keeps_the_gap_between_follow_ups() -> None:
    # Due Tue 24 Nov and Mon 30 Nov (4 working days apart); back on Mon 7 Dec.
    dues = [date(2026, 11, 24), date(2026, 11, 30)]
    assert shifted_dues(dues, date(2026, 12, 7)) == [
        date(2026, 12, 7),
        date(2026, 12, 11),
    ]
    # Already later than the pause: untouched.
    assert shifted_dues([date(2026, 12, 10)], date(2026, 12, 7)) == [date(2026, 12, 10)]
    assert shifted_dues([], date(2026, 12, 7)) == []
