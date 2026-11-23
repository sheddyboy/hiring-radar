"""UK Companies House public data API: company profile by number."""

import httpx
from pydantic import BaseModel

from app.config import get_settings
from app.integrations.http import request
from app.tracing import set_output, set_result_count, tool_span

BASE_URL = "https://api.company-information.service.gov.uk"
# Public page for a company, used as the evidence link.
PAGE_URL = "https://find-and-update.company-information.service.gov.uk/company/"


class Address(BaseModel):
    address_line_1: str | None = None
    locality: str | None = None
    postal_code: str | None = None
    country: str | None = None


class LastAccounts(BaseModel):
    # Filing type, e.g. "micro-entity", "small", "medium", "full".
    type: str | None = None
    made_up_to: str | None = None


class Accounts(BaseModel):
    last_accounts: LastAccounts | None = None


class CompanyProfile(BaseModel):
    company_number: str
    company_name: str
    company_status: str | None = None
    date_of_creation: str | None = None
    sic_codes: list[str] = []
    registered_office_address: Address | None = None
    accounts: Accounts | None = None


def accounts_label(profile: CompanyProfile) -> str:
    # Span output: what the last accounts say, since size bands come from them.
    last = profile.accounts.last_accounts if profile.accounts else None
    if last is None or not last.type:
        return "no accounts filed"
    label = f"accounts: {last.type}"
    return f"{label}, made up to {last.made_up_to}" if last.made_up_to else label


def auth() -> tuple[str, str]:
    # The API key is the basic auth username with an empty password.
    key = get_settings().companies_house_api_key
    if key is None:
        raise RuntimeError("COMPANIES_HOUSE_API_KEY is not set")
    return (key.get_secret_value(), "")


async def get_company(company_number: str) -> CompanyProfile | None:
    with tool_span("companies_house.company", company_number) as span:
        try:
            response = await request(
                "GET", f"{BASE_URL}/company/{company_number}", auth=auth()
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                set_result_count(span, 0)
                set_output(span, "not found")
                return None
            raise
        profile = CompanyProfile.model_validate(response.json())
        set_result_count(span, 1)
        set_output(span, accounts_label(profile))
    return profile


class SearchItem(BaseModel):
    company_number: str
    title: str
    company_status: str | None = None
    address: Address | None = None
    address_snippet: str | None = None


class SearchResults(BaseModel):
    items: list[SearchItem] = []


SEARCH_PAGE = 20


async def search_companies(name: str) -> list[SearchItem]:
    # Companies House's own name search: candidates only. Callers must check
    # name, status and registered address before trusting one (slice 16a found
    # that taking the top hit picked the wrong company).
    with tool_span("companies_house.search", name) as span:
        response = await request(
            "GET",
            f"{BASE_URL}/search/companies",
            params={"q": name, "items_per_page": SEARCH_PAGE},
            auth=auth(),
        )
        items = SearchResults.model_validate(response.json()).items
        set_result_count(span, len(items))
    return items
