import pytest
from pydantic import ValidationError

from app.features.projects.criteria import format_criteria
from app.features.projects.schemas import ProjectCriteria


def test_criteria_defaults_and_json_round_trip() -> None:
    criteria = ProjectCriteria(description="Series B healthtech in London")
    assert criteria.sectors == []
    assert criteria.example_companies == []
    dumped = criteria.model_dump(mode="json")
    assert ProjectCriteria.model_validate(dumped) == criteria


def test_criteria_requires_description() -> None:
    with pytest.raises(ValidationError):
        ProjectCriteria.model_validate({"sectors": ["fintech"]})


def test_criteria_stored_before_new_fields_still_validate() -> None:
    old = {"description": "UK fintech", "locations": ["UK"]}
    criteria = ProjectCriteria.model_validate(old)
    assert criteria.regions == []
    assert criteria.workplace_models == []
    assert criteria.exclude_role_keywords == []


def test_format_criteria_labels_new_fields_readably() -> None:
    text = format_criteria(
        {
            "description": "UK AI sales",
            "regions": ["London", "Manchester"],
            "workplace_models": ["onsite", "hybrid"],
            "revenue_ranges": ["£10m-£50m"],
            "ownership": ["pe_backed", "founder_owned"],
            "growth_signals": ["new office"],
            "competitors": ["Acme AI"],
            "exclude_role_keywords": ["SDR"],
            "funding_stages": [],
        }
    )
    assert "Cities or regions within those locations: London, Manchester" in text
    assert "Workplace models wanted: on-site, hybrid" in text
    assert "Estimated revenue: £10m-£50m" in text
    assert "Ownership: PE-backed, founder-owned" in text
    assert "Growth signals: new office" in text
    assert "Competitors or peers of: Acme AI" in text
    assert "Exclude roles matching: SDR" in text
    assert "Funding stages" not in text
