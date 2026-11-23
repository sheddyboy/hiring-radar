"""Company size bands, from Companies House accounts or a sourced headcount."""

# Companies House accounts types that say something reliable about size.
# "full" and "group" are left out: small companies may file full accounts too.
ACCOUNTS_BANDS = {
    "micro-entity": "Micro (UK accounts)",
    "small": "Small (UK accounts)",
    "total-exemption-small": "Small (UK accounts)",
    "total-exemption-full": "Small (UK accounts)",
    "abridged": "Small (UK accounts)",
    "unaudited-abridged": "Small (UK accounts)",
    "audit-exemption-subsidiary": "Small (UK accounts)",
    "medium": "Medium (UK accounts)",
}

HEADCOUNT_BANDS = (
    (10, "1-10 employees"),
    (50, "11-50 employees"),
    (200, "51-200 employees"),
    (500, "201-500 employees"),
    (1000, "501-1000 employees"),
)


def band_from_accounts(accounts_type: str | None) -> str | None:
    return ACCOUNTS_BANDS.get((accounts_type or "").lower())


def band_from_headcount(employees: int) -> str | None:
    if employees < 1:
        return None
    for limit, band in HEADCOUNT_BANDS:
        if employees <= limit:
            return band
    return "1000+ employees"
