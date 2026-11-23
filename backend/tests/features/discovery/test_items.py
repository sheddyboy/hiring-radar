from datetime import date

from app.features.companies.discovery.items import fact_value, parse_item
from tests.features.discovery.exa_items import CHECKS, candidates, raw_items


def test_item_becomes_a_candidate() -> None:
    hexarad = candidates()["Hexarad"]

    assert hexarad["domain"] == "hexarad.com"
    assert hexarad["exa_item_id"].startswith("witem_")
    assert hexarad["profile"]["hq_country"] == "United Kingdom"
    assert hexarad["profile"]["employees"] == 88
    assert {v["checks"] for v in hexarad["verdicts"]} == {
        "hq",
        "sector",
        "funding",
        "size",
        "ownership",
    }
    facts = hexarad["facts"]
    assert facts["funding_stage"]["value"] == "Private equity backed"
    assert facts["funding_date"]["value"] == date(2024, 8, 15)
    assert facts["employees"]["value"] == 125
    assert facts["funding_stage"]["refs"]
    assert "operating_countries" in facts


def test_missing_values_are_not_facts() -> None:
    # TympaHealth has no funding date in the fixture.
    assert "funding_date" not in candidates()["TympaHealth Technologies Ltd"]["facts"]


def test_unknown_criteria_check_other() -> None:
    parsed = parse_item(raw_items()[0], {}, {})
    assert {v["checks"] for v in parsed["verdicts"]} == {"other"}
    assert parsed["facts"] == {}


def test_fact_values() -> None:
    assert fact_value("employees", ["1,250"]) == 1250
    assert fact_value("employees", ["about fifty"]) is None
    assert fact_value("funding_date", ["2025-08-01"]) == date(2025, 8, 1)
    assert fact_value("funding_date", ["soon"]) is None
    assert fact_value("operating_countries", ["France, United Kingdom"]) == [
        "France",
        "United Kingdom",
    ]
    assert fact_value("funding_stage", ["Unknown"]) is None
    assert fact_value("hq_city", [""]) is None


def test_checks_map_by_description() -> None:
    assert set(CHECKS.values()) == {"hq", "sector", "funding", "size", "ownership"}


def test_keyword_text_reads_name_description_and_about() -> None:
    from app.features.companies.discovery.items import keyword_text

    text = keyword_text(candidates()["Evaro"])
    assert text.startswith("Evaro ")
    assert "digital health integration" in text
