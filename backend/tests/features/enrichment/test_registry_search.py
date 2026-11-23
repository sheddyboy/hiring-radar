import json

import httpx

from app.features.companies.enrichment import registry_search
from app.integrations.companies_house import SearchResults
from tests.conftest import load_fixture

ITEMS = SearchResults.model_validate(load_fixture("companies_house_search.json")).items


def pick(names: list[str], hq: str | None):
    return registry_search.pick_registration(ITEMS, names, hq)


def test_one_active_exact_name_in_the_hq_town_matches() -> None:
    item, report = pick(["Northwind Pay"], "London, United Kingdom")
    assert item is not None and item.company_number == "12345678"
    assert report["outcome"] == "matched"
    # The dissolved company of the same name was a candidate, not a match.
    assert report["candidates"]["06543210"] == "dissolved"


def test_postcode_area_also_counts() -> None:
    item, _ = pick(["Northwind Pay"], "1 Example St, EC1A 1AA")
    assert item is not None


def test_address_elsewhere_is_rejected() -> None:
    item, report = pick(["Northwind Pay"], "Manchester, United Kingdom")
    assert item is None
    assert report["outcome"] == "address_mismatch"


def test_no_hq_means_no_match() -> None:
    item, report = pick(["Northwind Pay"], None)
    assert item is None
    assert report["outcome"] == "no_hq_to_compare"


def test_names_compare_without_legal_suffixes_only() -> None:
    # "Holdings" and "Limited" are dropped, so Northwind matches its holding
    # company; "Northwind Pay Services" is still another company.
    item, _ = pick(["Northwind"], "London")
    assert item is not None and item.company_number == "11223344"
    item, report = pick(["Northwind Pay Services"], "London")
    assert item is None
    assert report["outcome"] == "address_mismatch"
    item, report = pick(["Northwind Payments"], "London")
    assert item is None
    assert report["outcome"] == "no_active_name_match"


def test_two_active_matches_are_ambiguous() -> None:
    item, report = pick(["Northwind Pay", "Northwind Pay Services"], "London")
    assert item is None
    assert report["outcome"] == "several_name_matches"


def test_town_must_match_as_a_word() -> None:
    item, _ = pick(["Northwind Pay"], "Londonderry")
    assert item is None


async def test_find_registration_verifies_the_profile(
    mock_http, monkeypatch, spans
) -> None:
    from pydantic import SecretStr

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "companies_house_api_key", SecretStr("ch"))

    def reply(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/search/companies":
            return httpx.Response(200, json=load_fixture("companies_house_search.json"))
        return httpx.Response(200, json=load_fixture("companies_house_company.json"))

    seen = mock_http(reply)
    profile, report = await registry_search.find_registration(
        "Northwind Pay", [], "London"
    )

    assert profile is not None and profile.company_number == "12345678"
    assert report["number"] == "12345678"
    assert seen[0].url.params["q"] == "Northwind Pay"
    span = next(
        s
        for s in spans.get_finished_spans()
        if s.name == "enrich.companies_house_search"
    )
    assert json.loads(span.attributes["output.value"])["outcome"] == "matched"


async def test_find_registration_survives_a_failed_search(
    mock_http, monkeypatch
) -> None:
    from pydantic import SecretStr

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "companies_house_api_key", SecretStr("ch"))
    mock_http(lambda req: httpx.Response(503))
    profile, report = await registry_search.find_registration("X", [], "London")
    assert profile is None
    assert report["outcome"] == "lookup_failed"
