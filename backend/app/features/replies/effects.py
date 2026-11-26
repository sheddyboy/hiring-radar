"""What a reply's class does to its opportunity. Pure.

The stage follows the class, applied from the stage the opportunity had when
the reply was first classified, so a class change re-applies cleanly. A
stage a consultant set to won or lost is never changed by a reply. Out of
office leaves the stage and pauses follow-ups instead of stopping them.
"""

from datetime import date

from app.features.tasks.schedule import add_working_days, working_days_between

STAGE_FOR = {
    "interested": "engaged",
    "meeting": "meeting",
    "referral": "engaged",
    "not_now": "nurture",
    "not_interested": "lost",
    "unsubscribe": "lost",
    "out_of_office": None,
}
FINAL = ("won", "lost")
# Without a stated return date, follow-ups pause this many working days.
PAUSE_WORKING_DAYS = 5


def new_stage(reply_class: str, stage_before: str) -> str:
    if stage_before in FINAL:
        return stage_before
    return STAGE_FOR[reply_class] or stage_before


def is_reply(reply_class: str | None) -> bool:
    # A real reply from the person: everything but an automatic out of office.
    return reply_class is not None and reply_class != "out_of_office"


def resume_on(return_on: date | None, received_on: date) -> date:
    # The working day after they are back, or a set pause with no date.
    if return_on:
        return add_working_days(return_on, 1)
    return add_working_days(received_on, PAUSE_WORKING_DAYS)


def shifted_dues(dues: list[date], until: date) -> list[date]:
    # Open follow-ups (oldest first) moved so the first is due no earlier
    # than `until`, keeping the working-day gaps between them, as a paused
    # sequence resumes. Ones already due later stay put.
    moved: list[date] = []
    for n, due in enumerate(dues):
        if n == 0:
            moved.append(max(due, until))
        else:
            gap = working_days_between(dues[n - 1], due)
            moved.append(max(due, add_working_days(moved[-1], gap)))
    return moved
