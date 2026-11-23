import pytest

from app.features.companies.enrichment.size import (
    band_from_accounts,
    band_from_headcount,
)


@pytest.mark.parametrize(
    ("accounts", "band"),
    [
        ("micro-entity", "Micro (UK accounts)"),
        ("small", "Small (UK accounts)"),
        ("total-exemption-full", "Small (UK accounts)"),
        ("medium", "Medium (UK accounts)"),
        ("full", None),
        ("group", None),
        ("dormant", None),
        (None, None),
    ],
)
def test_band_from_accounts(accounts: str | None, band: str | None) -> None:
    assert band_from_accounts(accounts) == band


@pytest.mark.parametrize(
    ("employees", "band"),
    [
        (0, None),
        (1, "1-10 employees"),
        (50, "11-50 employees"),
        (150, "51-200 employees"),
        (1000, "501-1000 employees"),
        (5000, "1000+ employees"),
    ],
)
def test_band_from_headcount(employees: int, band: str | None) -> None:
    assert band_from_headcount(employees) == band
