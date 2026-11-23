"""Project criteria as prompt text, shared by discovery and vacancy matching."""

from typing import Any

CRITERIA_LABELS = {
    "description": "Description",
    "sectors": "Sectors",
    "locations": "Locations",
    "regions": "Cities or regions within those locations",
    "workplace_models": "Workplace models wanted",
    "company_sizes": "Company sizes",
    "funding_stages": "Funding stages",
    "revenue_ranges": "Estimated revenue",
    "ownership": "Ownership",
    "growth_signals": "Growth signals",
    "competitors": "Competitors or peers of",
    "target_roles": "Roles they may be hiring (and synonyms)",
    "exclude_role_keywords": "Exclude roles matching",
    "seniority_levels": "Seniority levels",
    "keywords": "Keywords",
    "exclude_keywords": "Exclude companies matching",
    "example_companies": "Example good-fit companies",
}

# Readable forms of the fixed criteria values.
VALUE_LABELS = {
    "onsite": "on-site",
    "founder_owned": "founder-owned",
    "vc_backed": "VC-backed",
    "pe_backed": "PE-backed",
    "public": "publicly listed",
    "subsidiary": "subsidiary of a larger group",
}


def format_criteria(criteria: dict[str, Any]) -> str:
    lines = []
    for key, label in CRITERIA_LABELS.items():
        value = criteria.get(key)
        if value:
            if isinstance(value, list):
                text = ", ".join(VALUE_LABELS.get(v, v) for v in value)
            else:
                text = value
            lines.append(f"{label}: {text}")
    return "\n".join(lines)
