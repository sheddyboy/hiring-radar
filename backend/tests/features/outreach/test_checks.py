import pytest

from app.features.outreach.checks import all_flags, usable

FACTS = [
    {
        "id": "F1",
        "kind": "role",
        "text": "The role: Chief Operating Officer, Manchester",
    },
    {
        "id": "F2",
        "kind": "company",
        "text": "Brightvault: Fintech, 201-500 employees, Series C",
    },
    {
        "id": "F3",
        "kind": "achievement",
        "text": "Candidate achievement: Took ARR from £8m to £30m in 18 months",
    },
    {
        "id": "F4",
        "kind": "achievement",
        "text": "Candidate achievement: Grew retention by 30%",
    },
]


def reasons(flags: list[dict]) -> list[tuple[str, str]]:
    return [(f["text"], f["reason"]) for f in flags]


def test_a_clean_draft_has_no_flags() -> None:
    body = (
        "As Brightvault scales its 201-500 strong team after its Series C, "
        "I am working with a COO who took ARR from £8m to £30m in 18 months "
        "and grew retention by 30%."
    )
    claims = [{"text": "took ARR from £8m to £30m", "facts": ["F3"]}]
    assert all_flags("A COO for Brightvault", body, FACTS, claims) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("They raised £45m last year.", [("£45m", "not_in_facts")]),
        ("Done in 12 months.", [("12 months", "not_in_facts")]),
        ("Grew 40% a year.", [("40%", "not_in_facts")]),
        ("After your Series D.", [("Series D", "not_in_facts")]),
        ("Email me at sam@firm.example", [("sam@firm.example", "contact_details")]),
        (
            "See www.firm.example/cfo for more",
            [("www.firm.example/cfo", "contact_details")],
        ),
        # A phone number is flagged once, as contact details, not as a number too.
        ("Call 07700 900123 today", [("07700 900123", "contact_details")]),
    ],
)
def test_text_checks(body: str, expected: list) -> None:
    assert reasons(all_flags("Subject", body, FACTS)) == expected


def test_numbers_match_ignoring_spaces_and_commas() -> None:
    assert all_flags("Subject", "From £ 8m to £30m.", FACTS) == []


def test_claims_must_cite_known_facts() -> None:
    claims = [
        {"text": "Brightvault is growing fast", "facts": []},
        {"text": "the board wants a COO", "facts": ["F9"]},
        {"text": "a COO from fintech", "facts": ["f1"]},
    ]
    assert reasons(all_flags("Subject", "Plain body.", FACTS, claims)) == [
        ("Brightvault is growing fast", "uncited"),
        ("the board wants a COO", "unknown_fact"),
    ]


def test_repeats_are_flagged_once() -> None:
    flags = all_flags("£45m", "We raised £45m.", FACTS)
    assert reasons(flags) == [("£45m", "not_in_facts")]


@pytest.mark.parametrize(
    ("subject", "body", "ok"),
    [
        ("Hi", "Body", True),
        ("", "Body", False),
        ("Hi", "  ", False),
        ("x" * 121, "Body", False),
        ("Hi", "x" * 1501, False),
    ],
)
def test_usable(subject: str, body: str, ok: bool) -> None:
    assert usable(subject, body) is ok
