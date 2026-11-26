from datetime import UTC, datetime

from app.features.outreach.facts import build_facts

ROLE = {
    "company_name": "Brightvault",
    "company_sector": "Fintech",
    "company_size_band": "201-500 employees",
    "company_funding_stage": "Series C",
    "vacancy_title": "Chief Operating Officer",
    "vacancy_location": "Manchester",
    "hiring_manager_role": "CEO",
}
NEWS = {
    "company_name": "Tallyhawk",
    "company_sector": None,
    "company_size_band": None,
    "company_funding_stage": "Series B",
    "vacancy_title": None,
    "signal_summary": "Tallyhawk opened a Berlin office.",
    "signal_published_at": datetime(2026, 11, 4, tzinfo=UTC),
    "hiring_manager_role": "CEO",
}
CANDIDATE = {
    "headline": "COO who launched regulated investing products",
    "current_title": "Chief Operating Officer",
    "achievements": [
        "Took an ISA live in seven months",
        "Scaled operations to a million users",
    ],
}
SENDER = {"name": "Demo Consultant", "firm": "Demo Search Partners"}
SIGNALS = [
    {
        "summary": "Brightvault launched stocks and shares ISAs.",
        "published_at": datetime(2026, 10, 20, tzinfo=UTC),
    }
]


def test_role_led_facts_are_numbered_in_order() -> None:
    facts = build_facts(ROLE, SIGNALS, CANDIDATE, None, SENDER)
    assert [f["id"] for f in facts] == [f"F{n}" for n in range(1, len(facts) + 1)]
    assert [f["kind"] for f in facts] == [
        "role",
        "company",
        "signal",
        "hiring_manager",
        "candidate",
        "achievement",
        "achievement",
        "sender",
    ]
    assert facts[0]["text"] == "The role: Chief Operating Officer, Manchester"
    assert facts[1]["text"] == "Brightvault: Fintech, 201-500 employees, Series C"
    assert (
        facts[2]["text"]
        == "News (20 Oct 2026): Brightvault launched stocks and shares ISAs."
    )
    assert facts[-1]["text"] == "From: Demo Consultant, Demo Search Partners"


def test_news_lead_uses_the_news_and_does_not_repeat_it() -> None:
    signals = [{"summary": "Tallyhawk opened a Berlin office.", "published_at": None}]
    facts = build_facts(NEWS, signals, None, None, SENDER)
    assert facts[0]["text"] == "News (04 Nov 2026): Tallyhawk opened a Berlin office."
    assert facts[1]["text"] == "Tallyhawk: Series B"
    assert [f["kind"] for f in facts].count("signal") == 0


def test_only_the_contacts_first_name() -> None:
    contact = {"full_name": "Isolde Brannigan", "job_title": "Chief Executive Officer"}
    facts = build_facts(ROLE, [], None, contact, SENDER)
    [fact] = [f for f in facts if f["kind"] == "contact"]
    assert fact["text"] == "Addressed to: Isolde, Chief Executive Officer"
    assert "Brannigan" not in str(facts)
