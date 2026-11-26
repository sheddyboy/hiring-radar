"""The fake contact provider: fictional people from the demo dataset.

Stands in for a paid provider (Lusha) in the portfolio build. It answers only
for `.example` domains, the reserved domains every demo company uses, and
raises for anything else, so it can never return a real person.
"""

from typing import Any

from app.integrations.contacts.titles import holds_role

DEMO_SUFFIX = ".example"


def load_people(domain: str) -> tuple[str, list[dict[str, Any]]]:
    # (company key, its fictional people) for the demo company on this domain.
    # Imported here, not at the top: the demo seed imports the outreach checks,
    # which reach this package through the title matcher.
    from app.features.demo.build import load_data

    data = load_data()
    # Discover-only companies (slice 27c) have people too, once found.
    for company in data["companies"] + data.get("discoverable", []):
        if company["domain"] == domain:
            return company["key"], company.get("people", [])
    return "", []


async def find_people(domain: str, roles: list[str]) -> list[dict[str, Any]]:
    if not domain.endswith(DEMO_SUFFIX):
        raise ValueError("The fake contact provider only serves .example domains")
    key, people = load_people(domain)
    found: list[dict[str, Any]] = []
    # People holding the first role come first, then the next role's.
    for role in roles:
        for n, person in enumerate(people):
            ref = f"fake:{key}:{n}"
            if holds_role(person["title"], role) and ref not in {
                p["provider_ref"] for p in found
            }:
                found.append(
                    {
                        "full_name": person["name"],
                        "job_title": person["title"],
                        "email": person["email"],
                        "provider_ref": ref,
                    }
                )
    return found
