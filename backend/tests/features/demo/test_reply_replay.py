from datetime import date

import pytest

from app.features.demo import replay_llm
from app.features.demo.examples import example_replies, return_date
from app.features.replies.checks import checked_class
from app.features.replies.prompts import reply_classify
from app.features.replies.shapes import ReplyClass

TODAY = date(2026, 11, 25)
OPP = {"company_name": "Northwind Pay", "vacancy_title": "Chief Financial Officer"}
LAST = {"subject": "A CFO for Northwind Pay's next stage", "sent_on": "19 Nov 2026"}


def classify(text: str) -> dict | None:
    prompt = reply_classify(OPP, LAST, text, TODAY.isoformat())[-1].content
    answer = ReplyClass(**replay_llm.reply_classify(prompt))
    return checked_class(answer, TODAY)


def test_examples_are_fictional_and_dated_from_today() -> None:
    examples = example_replies(TODAY)
    assert [e["key"] for e in examples] == [
        "meeting",
        "out_of_office",
        "not_now",
        "referral",
        "unsubscribe",
    ]
    ooo = next(e for e in examples if e["key"] == "out_of_office")
    assert "Thursday 3 December" in ooo["text"] and "{" not in ooo["text"]
    assert all("@" not in e["text"] and "http" not in e["text"] for e in examples)


@pytest.mark.parametrize("example", example_replies(TODAY), ids=lambda e: e["key"])
def test_each_example_classifies_as_recorded_and_passes_the_checks(example) -> None:
    values = classify(example["text"])
    assert values is not None and values["class"] == example["key"]
    assert values["confidence"] == "high"
    if example["key"] == "out_of_office":
        assert values["return_on"] == return_date(TODAY)
    if example["key"] == "referral":
        assert values["referral_role"] == "Chair of the Board"


@pytest.mark.parametrize(
    ("text", "cls"),
    [
        ("I'm on annual leave this week.", "out_of_office"),
        ("Not interested, thanks.", "not_interested"),
        ("Could we have a call on Friday?", "meeting"),
        ("Sounds good, send me more.", "interested"),
    ],
)
def test_the_fallback_classifies_other_text(text: str, cls: str) -> None:
    values = classify(text)
    assert values["class"] == cls and values["confidence"] == "medium"
