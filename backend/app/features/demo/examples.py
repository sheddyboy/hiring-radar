"""Fictional example replies for the demo (slice 34), dated from today.

The out-of-office example says it is back six working days from today, so
the video never shows a date in the past and the pause visibly moves the
follow-ups; the replay answer works the same date out from the reply's
received date.
"""

from datetime import date
from typing import Any

from app.features.demo.build import load_data
from app.features.tasks.schedule import add_working_days

RETURN_WORKING_DAYS = 6


def return_date(day: date) -> date:
    return add_working_days(day, RETURN_WORKING_DAYS)


def example_replies(today: date) -> list[dict[str, Any]]:
    back = return_date(today)
    text_date = f"{back:%A} {back.day} {back:%B}"
    return [
        {
            "key": e["key"],
            "label": e["label"],
            "company": e["company"],
            "text": e["text"].replace("{return_date}", text_date),
        }
        for e in load_data()["example_replies"]
    ]
