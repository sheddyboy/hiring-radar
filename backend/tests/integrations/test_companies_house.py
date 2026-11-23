import httpx

from app.integrations.companies_house import get_company
from tests.conftest import load_fixture


async def test_get_company(mock_http, api_keys) -> None:
    body = load_fixture("companies_house_company.json")
    mock_http(lambda req: httpx.Response(200, json=body))
    profile = await get_company("12345678")

    assert profile is not None
    assert profile.company_name == "NORTHWIND PAY LIMITED"
    assert profile.sic_codes == ["64999", "66190"]
    assert profile.accounts.last_accounts.type == "small"
    assert profile.registered_office_address.postal_code == "EC1A 1AA"


async def test_get_company_not_found(mock_http, api_keys) -> None:
    mock_http(lambda req: httpx.Response(404, json={"errors": []}))
    assert await get_company("00000000") is None


async def test_company_span_says_what_the_accounts_are(
    mock_http, api_keys, spans
) -> None:
    mock_http(
        lambda req: httpx.Response(
            200, json=load_fixture("companies_house_company.json")
        )
    )
    await get_company("12345678")
    (span,) = spans.get_finished_spans()
    assert span.attributes["output.value"] == ("accounts: small, made up to 2025-12-31")


async def test_search_companies(mock_http, api_keys) -> None:
    from app.integrations.companies_house import search_companies

    seen = mock_http(
        lambda req: httpx.Response(
            200, json=load_fixture("companies_house_search.json")
        )
    )
    items = await search_companies("Northwind Pay")

    assert [i.company_number for i in items][:2] == ["12345678", "08765432"]
    assert items[0].address.locality == "London"
    assert seen[0].url.path == "/search/companies"
    assert seen[0].url.params["items_per_page"] == "20"
