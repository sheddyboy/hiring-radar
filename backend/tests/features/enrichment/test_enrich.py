import json
from datetime import date

import pytest

from app.config import get_settings
from app.features.companies.enrichment.enrich import gather_company, site_sources
from app.features.companies.enrichment.shapes import (
    EnrichmentFacts,
    Funding,
    Geography,
    Headcount,
    Sector,
)
from tests.features.enrichment.conftest import DOMAIN, HOME, company, site

PRESS = f"https://{DOMAIN}/press/series-b"
CONTACT = f"https://{DOMAIN}/contact"
NEWS = "https://news.example.com/northwind-pay-series-b"
AU_NEWS = "https://au-news.example.com/northwind-pay-group"
CH_PAGE = "https://find-and-update.company-information.service.gov.uk/company/12345678"


def good_facts() -> EnrichmentFacts:
    return EnrichmentFacts(
        funding=Funding(
            stage="Series B",
            amount="$40m",
            date="2026-10",
            source_url=PRESS,
            quote="has raised a $40m Series B",
        ),
        headcount=Headcount(
            employees=150, source_url=PRESS, quote="We now employ 150 people"
        ),
        geographies=[
            Geography(
                place="London", source_url=CONTACT, quote="London (headquarters)"
            ),
            Geography(place="Berlin", source_url=CONTACT, quote="Dublin and Berlin"),
            Geography(place="berlin", source_url=NEWS, quote="an office in Berlin"),
        ],
        sector=Sector(
            label=" payments ", source_url=HOME, quote="Payments for small businesses"
        ),
    )


def company_span(spans):
    (span,) = [s for s in spans.get_finished_spans() if s.name == "enrich.company"]
    return span, json.loads(span.attributes["output.value"])


async def test_linkedin_and_number_come_from_the_website(world) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())

    # The slug that matches the company, not the group page linked first.
    assert found["values"]["linkedin_url"] == (
        "https://www.linkedin.com/company/northwind-pay"
    )
    assert found["sources"]["linkedin_url"] == HOME
    # Modulr's number on the page is rejected by name; ours is verified.
    assert world["ch_calls"] == ["09897919", "12345678"]
    assert found["replace"] == {"companies_house_number": "12345678"}
    assert found["sources"]["companies_house_number"] == HOME
    # Size from the verified company's accounts.
    assert found["values"]["size_band"] == "Small (UK accounts)"
    assert found["sources"]["size_band"] == CH_PAGE
    [ch] = [e for e in found["evidence"] if e["source_type"] == "companies_house"]
    assert ch["extract"].endswith("last accounts filed as small made up to 2025-12-31")


async def test_facts_come_from_the_site_pages(world) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())
    values, sources = found["values"], found["sources"]
    assert values["funding_note"] == "Series B, $40m, 2026-10"
    assert values["funding_date"] == date(2026, 10, 1)
    assert values["operating_geographies"] == ["London", "Berlin"]
    assert sources["funding_note"] == PRESS
    assert sources["operating_geographies"] == CONTACT
    assert found["complete"] is True
    # No web search: the site's pages are the only LLM sources.
    assert world["searches"] == []


async def test_only_the_company_pages_reach_the_llm(world) -> None:
    seen = []

    def reply(messages):
        seen.append(" ".join(str(m.content) for m in messages))
        return good_facts()

    world["replies"]["EnrichmentFacts"] = reply
    await gather_company(company())
    prompt = seen[0]
    assert PRESS in prompt and CONTACT in prompt
    assert NEWS not in prompt
    assert "linkedin.com" not in prompt


def test_a_page_read_with_and_without_www_is_sent_once() -> None:
    home = {"url": "https://acme.com", "extract": "Acme. Payments."}
    texts = [
        {"url": "https://www.acme.com/", "text": "again"},
        {"url": "https://acme.com/about", "text": "x"},
    ]
    sources = site_sources({"home": home, "texts": texts})
    assert list(sources) == ["https://acme.com", "https://acme.com/about"]


async def test_stored_number_kept_when_site_confirms_it(world) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company(companies_house_number="12345678"))
    assert found["replace"] == {}
    # The source is still recorded, so later runs know it was verified.
    assert found["sources"]["companies_house_number"] == HOME


async def test_wrong_stored_number_is_replaced(world, spans) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company(companies_house_number="14361848"))
    assert found["replace"] == {"companies_house_number": "12345678"}
    _, report = company_span(spans)
    assert report["companies_house"]["stored"] == "14361848"
    assert report["companies_house"]["replaced"] is True
    assert report["companies_house"]["site_numbers"]["09897919"] == (
        "name_mismatch: MODULR FS LIMITED"
    )


async def test_verified_number_is_not_checked_again(world) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    await gather_company(
        company(
            companies_house_number="12345678",
            field_sources={"companies_house_number": HOME},
            size_band="Small",
        )
    )
    assert world["ch_calls"] == []
    assert world["site_calls"][0][2] is False  # need_number


async def test_headcount_when_accounts_say_nothing(world) -> None:
    world["registry"]["12345678"]["accounts"] = {"last_accounts": {"type": "full"}}
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())
    assert found["values"]["size_band"] == "51-200 employees"
    assert found["sources"]["size_band"] == PRESS


async def test_no_linkedin_on_the_site_leaves_it_empty(world, spans) -> None:
    world["site"] = site(linkedin_links=[], linkedin_page_url=None)
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())
    assert "linkedin_url" not in found["values"]
    _, report = company_span(spans)
    assert report["empty"] == {"linkedin_url": "linkedin_not_on_site"}


async def test_made_up_quotes_and_unknown_sources_are_dropped(world, spans) -> None:
    world["registry"]["12345678"]["accounts"] = None
    world["replies"]["EnrichmentFacts"] = EnrichmentFacts(
        funding=Funding(
            stage="Series C",
            amount="$100m",
            date=None,
            source_url=PRESS,
            quote="raised a $100m Series C",
        ),
        headcount=Headcount(
            employees=40, source_url=AU_NEWS, quote="now has 40 employees"
        ),
        geographies=[],
        sector=None,
    )
    found = await gather_company(company())
    assert "funding_note" not in found["values"]
    assert "size_band" not in found["values"]
    _, report = company_span(spans)
    reasons = {d["fact"]: d["reason"] for d in report["dropped"]}
    assert reasons == {"funding": "quote_not_found", "headcount": "unknown_source"}
    assert report["empty"]["funding"] == "dropped"
    assert report["empty"]["operating_geographies"] == "not_in_sources"


async def test_filled_fields_are_not_looked_up(world) -> None:
    full = company(
        linkedin_url="https://www.linkedin.com/company/mine",
        size_band="Consultant says 200",
        funding_note="Series A",
        sector="Consultant's sector",
        companies_house_number="12345678",
        field_sources={"companies_house_number": HOME},
    )
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(full)
    # Only geographies are wanted, and they come from the site's pages; the
    # consultant's sector is never looked up again.
    assert set(found["values"]) == {"operating_geographies"}


async def test_nothing_wanted_means_no_calls(world) -> None:
    full = company(
        linkedin_url="https://www.linkedin.com/company/mine",
        size_band="Small",
        funding_stage="Seed",
        operating_geographies=["UK"],
        sector="Payments",
        companies_house_number="12345678",
        field_sources={"companies_house_number": HOME},
    )
    found = await gather_company(full)
    assert world["site_calls"] == [] and world["searches"] == []
    assert world["llm_calls"] == []
    assert found["values"] == {} and found["replace"] == {}


async def test_site_that_does_not_load(world, spans) -> None:
    world["site"] = None
    found = await gather_company(company())
    assert found["values"] == {}
    # Not stamped as enriched, so the next run tries the site again.
    assert found["complete"] is False
    _, report = company_span(spans)
    assert report["website"]["loaded"] is False
    assert report["empty"]["linkedin_url"] == "site_did_not_load"
    assert report["empty"]["funding"] == "no_sources"


async def test_without_a_companies_house_key_numbers_are_skipped(
    world, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "companies_house_api_key", None)
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())
    assert world["ch_calls"] == []
    assert found["replace"] == {}
    assert found["values"]["size_band"] == "51-200 employees"


async def test_company_span_groups_and_never_holds_linkedin_text(world, spans) -> None:
    world["replies"]["EnrichmentFacts"] = good_facts()
    await gather_company(company())
    span, report = company_span(spans)
    assert span.attributes["openinference.span.kind"] == "CHAIN"
    assert span.attributes["input.value"] == f"Northwind Pay ({DOMAIN})"
    assert report["website"]["picked"] == (
        "https://www.linkedin.com/company/northwind-pay"
    )
    assert report["size_source"] == "companies_house"
    assert report["sources_sent"] == 3  # homepage and 2 own pages
    text = json.dumps(dict(span.attributes))
    assert "jane-example" not in text and "400 employees" not in text


ABOUT = f"https://{DOMAIN}/about"
ABOUT_TEXT = "About Northwind Pay. We closed a $12m Series A in 2026. " + "x" * 1500


async def test_site_pages_are_sources(world, spans) -> None:
    world["site"] = site(texts=[{"url": ABOUT, "text": ABOUT_TEXT}])
    seen = []

    def reply(messages):
        seen.append(" ".join(str(m.content) for m in messages))
        return EnrichmentFacts(
            funding=Funding(
                stage="Series A",
                amount="$12m",
                date="2026",
                source_url=ABOUT,
                quote="We closed a $12m Series A",
            ),
            headcount=None,
            geographies=[],
            sector=None,
        )

    world["replies"]["EnrichmentFacts"] = reply
    found = await gather_company(company())
    assert ABOUT in seen[0]
    assert found["sources"]["funding_note"] == ABOUT


async def test_legal_name_on_the_site_verifies_the_number(world, spans) -> None:
    # Brand "Marrow"; the registry knows the company as NORTHWIND PAY LIMITED.
    world["site"] = site(legal_names=["Northwind Pay Limited"])
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company(name="Marrow", domain="onmarrow.com"))
    assert found["replace"] == {"companies_house_number": "12345678"}
    _, report = company_span(spans)
    assert report["companies_house"]["site_numbers"]["12345678"] == (
        "verified (legal name)"
    )


async def test_a_cited_url_with_www_added_still_matches(world) -> None:
    facts = good_facts()
    facts.funding.source_url = f"https://www.{DOMAIN}/press/series-b/"
    world["replies"]["EnrichmentFacts"] = facts
    found = await gather_company(company())
    # Stored as the URL we supplied, not the one the LLM wrote.
    assert found["sources"]["funding_note"] == PRESS


async def test_sector_is_a_short_label_quoted_from_the_site(world) -> None:
    # 25 Nov review, finding 6: discovered companies had no sector at all.
    world["replies"]["EnrichmentFacts"] = good_facts()
    found = await gather_company(company())
    assert found["values"]["sector"] == "Payments"
    assert found["sources"]["sector"] == HOME
    extracts = [e["extract"] for e in found["evidence"]]
    assert "Payments for small businesses" in extracts


@pytest.mark.parametrize(
    ("label", "quote"),
    [
        ("Payments", "the leading global bank"),  # quote not on any page
        ("Payments for small and medium businesses across Europe", "Payments"),
        ("Payments, call ops@northwind.com", "Payments"),
    ],
)
async def test_unquoted_or_odd_sectors_are_dropped(world, label, quote) -> None:
    facts = good_facts()
    facts.sector = Sector(label=label, source_url=HOME, quote=quote)
    world["replies"]["EnrichmentFacts"] = facts
    found = await gather_company(company())
    assert "sector" not in found["values"]
    assert any(d["fact"] == "sector" for d in found["report"]["dropped"])
