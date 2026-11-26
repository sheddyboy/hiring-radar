from datetime import UTC, datetime, timedelta

import pytest

from app.features.demo import replay_llm
from app.features.demo.build import load_data
from app.features.outreach.checks import all_flags
from app.features.outreach.facts import build_facts
from app.features.tasks.follow_up import earlier_facts, re_subject
from app.features.tasks.prompts import follow_up_draft

NOW = datetime(2026, 11, 25, 9, tzinfo=UTC)
SENDER = {"name": "Demo Consultant", "firm": "Demo Search Partners"}


def prompt(company_key: str, title: str, step: int) -> tuple[str, list[dict]]:
    # The prompt and facts the follow_up_draft run would build for it.
    data = load_data()
    c = next(c for c in data["companies"] if c["key"] == company_key)
    vacancy = next(v for v in c["vacancies"] if v["title"] == title)
    candidate = next(x for x in data["candidates"] if x["key"] == "cfo_payments")
    o = {
        "company_name": c["name"],
        "company_domain": c["domain"],
        "company_sector": c["sector"],
        "vacancy_title": vacancy["title"],
        "vacancy_location": vacancy["location"],
        "hiring_manager_role": "CEO",
    }
    signals = [
        {"summary": s["summary"], "published_at": NOW - timedelta(days=s["days"])}
        for s in sorted(c["signals"], key=lambda s: s["days"])
        if s["days"] <= 90
    ][:3]
    person = c["people"][0]
    contact = {"full_name": person["name"], "job_title": person["title"]}
    facts = build_facts(o, signals, candidate, contact, SENDER)
    sent = [
        {
            "kind": "first_touch",
            "sent_at": NOW - timedelta(days=6),
            "subject": "A CFO for Northwind Pay's next stage",
            "body": "Hello Tamsin,\n\nCongratulations on the $90m Series C.",
        }
    ]
    facts = earlier_facts(facts, sent)
    messages = follow_up_draft(
        o, facts, step, [{"sent_on": "19 Nov 2026", "body": "..."}]
    )
    return messages[-1].content, facts


@pytest.mark.parametrize("step", [1, 2])
def test_recorded_follow_ups_pass_the_checks(step: int) -> None:
    text, facts = prompt("northwind", "Chief Financial Officer", step)
    reply = replay_llm.follow_up_draft(text)
    subject = re_subject("A CFO for Northwind Pay's next stage")
    assert reply["body"].startswith("Hello Tamsin,")
    assert reply["body"].endswith("Demo Consultant, Demo Search Partners")
    assert all(c["facts"] for c in reply["claims"])
    assert all_flags(subject, reply["body"], facts, reply["claims"]) == []
    assert len(reply["body"].split()) < 110


def test_the_two_steps_differ() -> None:
    one = replay_llm.follow_up_draft(
        prompt("northwind", "Chief Financial Officer", 1)[0]
    )
    two = replay_llm.follow_up_draft(
        prompt("northwind", "Chief Financial Officer", 2)[0]
    )
    assert one["body"] != two["body"] and "last note" in two["body"]


def test_fallback_follow_up_passes_the_checks() -> None:
    text, facts = prompt("northwind", "VP Finance, Europe", 1)
    reply = replay_llm.follow_up_draft(text)
    assert "earlier email" in reply["body"]
    assert all_flags("Re: x", reply["body"], facts, reply["claims"]) == []
