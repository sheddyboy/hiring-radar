"""When follow-ups fall due. Pure functions.

Two email follow-ups after a first email, at 3 and 7 working days from the
day it was sent (UK date). Working days are Monday to Friday; known limit: UK
bank holidays are not skipped.
"""

from datetime import date, datetime, timedelta

from app.features.schedules.rules import TZ

# (step, working days after the first email was sent)
FOLLOW_UPS = ((1, 3), (2, 7))
LAST_STEP = FOLLOW_UPS[-1][0]


def add_working_days(day: date, n: int) -> date:
    # n working days after `day`, or before it when n is negative.
    step = timedelta(days=1 if n >= 0 else -1)
    current, left = day, abs(n)
    while left > 0:
        current += step
        if current.weekday() < 5:
            left -= 1
    return current


def working_days_between(start: date, end: date) -> int:
    # Working days from `start` to `end` (0 when end is not after start).
    days, current = 0, start
    while current < end:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days += 1
    return days


def uk_date(moment: datetime) -> date:
    return moment.astimezone(TZ).date()


def follow_up_dates(sent_at: datetime) -> list[tuple[int, date]]:
    sent_on = uk_date(sent_at)
    return [(step, add_working_days(sent_on, days)) for step, days in FOLLOW_UPS]
