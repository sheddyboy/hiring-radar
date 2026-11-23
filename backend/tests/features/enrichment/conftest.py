"""Fakes for enrichment tests: the company's site, Companies House from saved
fixtures and the LLM. No network or database."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.features.companies.enrichment import enrich
from app.integrations import companies_house, llm
from app.integrations.companies_house import CompanyProfile, SearchItem
from tests.conftest import load_fixture
from tests.fake_llm import fake_llm

DOMAIN = "northwindpay.co.uk"
HOME = f"https://{DOMAIN}/"


def company(**values: Any) -> dict[str, Any]:
    row = {
        "id": uuid4(),
        "name": "Northwind Pay",
        "domain": DOMAIN,
        "linkedin_url": None,
        "size_band": None,
        "funding_note": None,
        "funding_stage": None,
        "funding_date": None,
        "operating_geographies": None,
        "companies_house_number": None,
        "field_sources": {},
    }
    return row | values


def site(**values: Any) -> dict[str, Any]:
    facts = {
        "home": {
            "url": HOME,
            "extract": "Northwind Pay. Payments for small businesses.",
        },
        "pages": [HOME],
        "linkedin_links": [
            "https://www.linkedin.com/company/northwind-pay-group",
            "https://www.linkedin.com/company/northwind-pay",
        ],
        "linkedin_page_url": HOME,
        "numbers": ["09897919", "12345678"],
        "number_page_url": HOME,
        "legal_names": [],
        # The pages read on the site, whose text goes to the facts call.
        "texts": [
            {
                "url": f"https://{DOMAIN}/contact",
                "text": "Our offices: London (headquarters), Dublin and Berlin.",
            },
            {
                "url": f"https://{DOMAIN}/press/series-b",
                "text": "Today Northwind Pay has raised a $40m Series B led by "
                "Example Ventures. We now employ 150 people across three offices.",
            },
        ],
    }
    return facts | values


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    profile = load_fixture("companies_house_company.json")
    w: dict[str, Any] = {
        "replies": {},
        "llm_calls": [],
        "llm_names": [],
        # Enrichment no longer searches the web; tests assert this stays empty.
        "searches": [],
        "site": site(),
        "site_calls": [],
        "registry": {
            "09897919": profile | {"company_name": "MODULR FS LIMITED"},
            "12345678": profile | {"company_name": "NORTHWIND PAY LIMITED"},
        },
        "ch_calls": [],
        "ch_search": [],  # SearchItem dicts the name search returns
        "ch_searches": [],
    }
    monkeypatch.setattr(
        llm, "get_llm", fake_llm(w["replies"], w["llm_calls"], w["llm_names"])
    )

    async def read_site(company, want, need_number, found):
        # Recorded as (domain, need_linkedin, need_number).
        w["site_calls"].append((company["domain"], "linkedin_url" in want, need_number))
        return w["site"]

    async def get_company(number):
        w["ch_calls"].append(number)
        data = w["registry"].get(number)
        return CompanyProfile.model_validate(data) if data else None

    monkeypatch.setattr(enrich, "read_site", read_site)

    async def search_companies(name):
        w["ch_searches"].append(name)
        return [SearchItem.model_validate(i) for i in w["ch_search"]]

    monkeypatch.setattr(companies_house, "get_company", get_company)
    monkeypatch.setattr(companies_house, "search_companies", search_companies)
    monkeypatch.setattr(get_settings(), "companies_house_api_key", SecretStr("ch"))
    return w
