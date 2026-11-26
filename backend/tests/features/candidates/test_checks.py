import pytest
from pydantic import ValidationError

from app.features.candidates.checks import has_contact_details
from app.features.candidates.schemas import CandidateCreate, CandidateUpdate

BASE = {
    "headline": "CFO who took a lender to Series C",
    "current_title": "CFO",
    "seniority": "executive",
}


@pytest.mark.parametrize(
    "text",
    [
        "reach me at cfo@lender.example",
        "see https://lender.example/team",
        "www.lender.example",
        "+44 20 7946 0000",
        "07700 900123",
        "(020) 7946-0000",
    ],
)
def test_contact_details_are_caught(text: str) -> None:
    assert has_contact_details(text)


@pytest.mark.parametrize(
    "text",
    [
        "Grew revenue from £10m to £40m",
        "CFO 2019-2023",
        "Roles 2012-2016 and 2016-2019",
        "Led a team of 120",
        "Series B to C in 18 months",
    ],
)
def test_career_facts_pass(text: str) -> None:
    assert not has_contact_details(text)


def test_create_cleans_and_defaults() -> None:
    c = CandidateCreate(
        **BASE,
        sectors=[" Fintech ", "fintech", "Fintech", ""],
        achievements=["  Raised  a $60m Series C  "],
    )
    assert c.headline == "CFO who took a lender to Series C"
    assert c.sectors == ["Fintech", "fintech"]
    assert c.achievements == ["Raised a $60m Series C"]
    assert c.availability == "open_to_offers" and c.summary == ""


@pytest.mark.parametrize(
    "extra",
    [
        {"summary": "Call +44 20 7946 0000"},
        {"achievements": ["Profile at https://example.com/x"]},
        {"locations": ["London", "x@y.example"]},
        {"achievements": ["a"] * 6},
        {"seniority": "chief"},
    ],
)
def test_create_refuses(extra: dict) -> None:
    with pytest.raises(ValidationError):
        CandidateCreate(**(BASE | extra))


def test_update_needs_something_and_no_blank_required_fields() -> None:
    with pytest.raises(ValidationError):
        CandidateUpdate()
    with pytest.raises(ValidationError):
        CandidateUpdate(headline=None)
    assert CandidateUpdate(summary="Board-ready finance leader").model_dump(
        exclude_unset=True
    ) == {"summary": "Board-ready finance leader"}
