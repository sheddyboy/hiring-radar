from pathlib import Path
from typing import Any

import httpx
import pytest

from app.features.companies import website
from app.integrations import companies_house
from app.integrations.companies_house import CompanyProfile
from tests.conftest import load_fixture

FIXTURES = Path(__file__).parents[1] / "fixtures"
HOME = (FIXTURES / "site_home.html").read_text()


def test_parse_head_reads_title_and_description() -> None:
    head = website.parse_head(HOME)
    assert head["title"] == "Northwind Pay & Co | Payments for growing businesses"
    assert head["description"].startswith("Northwind Pay helps UK and European")


def test_parse_head_handles_missing_tags_and_trims() -> None:
    assert website.parse_head("<p>no head</p>") == {"title": "", "description": ""}
    long = f'<meta content="{"x" * 900}" name="Description">'
    assert len(website.parse_head(long)["description"]) == 500


def test_linkedin_links_from_links_and_page_data() -> None:
    # The JSON-LD link comes first in the page; the /in/ profile is ignored.
    assert website.linkedin_links(HOME) == [
        "https://www.linkedin.com/company/northwind-pay-group",
        "https://www.linkedin.com/company/northwind-pay",
    ]


@pytest.mark.parametrize(
    ("links", "expected"),
    [
        (
            [
                "https://www.linkedin.com/company/northwind-pay-group",
                "https://www.linkedin.com/company/northwind-pay",
            ],
            "https://www.linkedin.com/company/northwind-pay",
        ),
        (
            ["https://www.linkedin.com/company/123456"],
            "https://www.linkedin.com/company/123456",
        ),
        ([], None),
    ],
)
def test_pick_linkedin_prefers_the_matching_slug(links, expected) -> None:
    assert website.pick_linkedin(links, "Northwind Pay Ltd", "northwindpay.com") in (
        expected,
    )


def test_company_numbers_skip_regulator_vat_and_phone_numbers() -> None:
    # Modulr's number is a real company number; Companies House rejects it later
    # by name. The FCA, VAT and phone numbers never qualify.
    assert website.company_numbers(HOME) == ["09897919", "12345678"]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("Company No: 7495895", ["07495895"]),
        ("Registered in Scotland SC 123456.", ["SC123456"]),
        ("Registered company number NI654321", ["NI654321"]),
        ("Registered with the FCA under number 123456", []),
        ("Registered charity number 1234567", []),
    ],
)
def test_company_number_formats(text: str, numbers: list[str]) -> None:
    assert website.company_numbers(f"<p>{text}</p>") == numbers


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    served: dict[str, Any] = {"pages": {}, "seen": []}

    async def fetch_page(url):
        served["seen"].append(url)
        page = served["pages"].get(url)
        return {"url": url, "html": page} if page is not None else None

    monkeypatch.setattr(website, "fetch_page", fetch_page)
    return served


async def test_site_facts_from_the_homepage_only(pages) -> None:
    pages["pages"]["https://northwindpay.com"] = HOME
    facts = await website.find_site_facts("northwindpay.com")
    assert pages["seen"] == ["https://northwindpay.com"]
    assert facts["numbers"] == ["09897919", "12345678"]
    assert facts["home"]["extract"].startswith("Northwind Pay & Co")
    assert facts["linkedin_page_url"] == "https://northwindpay.com"
    assert facts["careers_url"] == "https://www.northwindpay.co.uk/careers"


async def test_site_facts_try_two_more_pages_when_needed(pages) -> None:
    pages["pages"]["https://fernleaf.com"] = "<title>Fernleaf</title>"
    pages["pages"]["https://fernleaf.com/about"] = (
        FIXTURES / "site_contact.html"
    ).read_text()
    facts = await website.find_site_facts("fernleaf.com")
    # /contact is missing, /about has both; /about-us is never tried.
    assert pages["seen"] == [
        "https://fernleaf.com",
        "https://fernleaf.com/contact",
        "https://fernleaf.com/about",
    ]
    assert facts["numbers"] == ["SC123456"]
    assert facts["linkedin_links"] == ["https://www.linkedin.com/company/fernleaf"]
    assert facts["number_page_url"] == "https://fernleaf.com/about"


async def test_site_facts_none_when_the_site_does_not_load(pages) -> None:
    assert await website.find_site_facts("gone.example") is None


async def test_fetch_page_keeps_the_final_url(mock_http, spans) -> None:
    mock_http(lambda req: httpx.Response(200, text=HOME))
    page = await website.fetch_page("https://northwindpay.com")
    assert page["url"] == "https://northwindpay.com"
    assert "company no." in page["html"]
    (span,) = [s for s in spans.get_finished_spans() if s.name == "website.fetch"]
    chars = span.attributes["page.text_chars"]
    assert chars == len(website.page_text(HOME)) > 0
    assert span.attributes["output.value"].endswith(f"({chars} chars of text)")


async def test_fetch_page_none_on_errors(mock_http, monkeypatch) -> None:
    from app.integrations import http

    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0)
    mock_http(lambda req: httpx.Response(404))
    assert await website.fetch_page("https://northwindpay.com/about") is None


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    base = load_fixture("companies_house_company.json")
    profiles = {
        "09897919": base
        | {"company_number": "09897919", "company_name": "MODULR FS LIMITED"},
        "12345678": base | {"company_name": "NORTHWIND PAY LIMITED"},
        "11111111": base
        | {"company_number": "11111111", "company_status": "dissolved"},
    }

    async def get_company(number):
        data = profiles.get(number)
        return CompanyProfile.model_validate(data) if data else None

    monkeypatch.setattr(companies_house, "get_company", get_company)
    return profiles


async def test_verified_number_needs_an_active_matching_company(registry) -> None:
    profile, outcomes = await website.verified_company_number(
        ["11111111", "09897919", "22222222", "12345678"],
        "Northwind Pay",
        "northwindpay.com",
    )
    assert profile.company_number == "12345678"
    assert outcomes == {
        "11111111": "dissolved",
        "09897919": "name_mismatch: MODULR FS LIMITED",
        "22222222": "not_found",
        "12345678": "verified",
    }


async def test_domain_label_also_matches(registry) -> None:
    # "Checkout.com" style brands: the domain label matches the registered name.
    profile, _ = await website.verified_company_number(["12345678"], "NWP", "nwp.com")
    assert profile is None
    profile, _ = await website.verified_company_number(
        ["12345678"], "NWP", "northwind.com"
    )
    assert profile is not None


async def test_a_legal_name_the_site_printed_also_matches(registry) -> None:
    # Brand "Marrow", registered as NORTHWIND PAY LIMITED in this fixture.
    profile, outcomes = await website.verified_company_number(
        ["09897919", "12345678"],
        "Marrow",
        "onmarrow.com",
        ["Northwind Pay Ltd"],
    )
    assert profile.company_number == "12345678"
    assert outcomes["12345678"] == "verified (legal name)"
    # A legal name must be the whole registered name, not part of it.
    profile, _ = await website.verified_company_number(
        ["12345678"], "Marrow", "onmarrow.com", ["Northwind Limited"]
    )
    assert profile is None


def test_legal_names_are_the_sites_own_entity_only() -> None:
    assert website.legal_names(HOME) == ["Northwind Pay Holdings Limited"]
    page = (
        "<p>Marrow is a trading name of Project Malcolm Limited, a company "
        "registered in England and Wales.</p><p>Copyright 2020 - 2026 Fintern Ltd.</p>"
    )
    assert website.legal_names(page) == ["Project Malcolm Limited", "Fintern Ltd"]
    # Too short to mean anything.
    assert website.legal_names("<p>© 2026 AB Ltd</p>") == []


def test_main_text_prefers_the_main_block() -> None:
    page = (
        "<body><nav>Home Pricing</nav>"
        "<main><h1>About</h1><p>We are 40 people.</p></main></body>"
    )
    assert website.main_text(page, 100) == "About We are 40 people."
    assert website.main_text("<p>Just text</p>", 4) == "Just"
    assert website.main_text("<p>A<!-- .logo{fill:red} --> B</p>", 50) == "A B"
    assert website.main_text(HOME, 3000).startswith("About us Careers")


async def test_site_facts_keep_legal_names(pages) -> None:
    pages["pages"]["https://northwindpay.com"] = HOME
    facts = await website.find_site_facts("northwindpay.com")
    assert facts["legal_names"] == ["Northwind Pay Holdings Limited"]


async def test_careers_url_linked_from_the_homepage(pages) -> None:
    pages["pages"]["https://northwindpay.com"] = HOME
    found = await website.find_careers_url("northwindpay.com")
    assert found == "https://www.northwindpay.co.uk/careers"
    assert pages["seen"] == ["https://northwindpay.com"]


async def test_careers_url_falls_back_to_common_paths(pages) -> None:
    pages["pages"]["https://acme.com"] = "<p>No links</p>"
    pages["pages"]["https://acme.com/jobs"] = "<h1>Jobs at Acme</h1>"
    assert await website.find_careers_url("acme.com") == "https://acme.com/jobs"
    assert pages["seen"] == [
        "https://acme.com",
        "https://acme.com/careers",
        "https://acme.com/jobs",
    ]


async def test_careers_url_none_when_the_site_shows_none(pages) -> None:
    pages["pages"]["https://acme.com"] = "<p>No links</p>"
    assert await website.find_careers_url("acme.com") is None
    assert await website.find_careers_url("gone.example") is None


async def test_careers_paths_that_redirect_away_do_not_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # /careers lands on a login host, /jobs bounces back to the homepage.
    landed = {
        "https://acme.com": "https://acme.com/",
        "https://acme.com/careers": "https://login.example.net/",
        "https://acme.com/jobs": "https://acme.com/",
    }

    async def fetch_page(url):
        return {"url": landed[url], "html": "<p>No links</p>"}

    monkeypatch.setattr(website, "fetch_page", fetch_page)
    assert await website.find_careers_url("acme.com") is None
