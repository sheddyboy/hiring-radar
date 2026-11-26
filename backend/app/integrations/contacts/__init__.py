"""Contact providers: find people holding a role at a company.

New provider = one module with
`async def find_people(domain: str, roles: list[str]) -> list[dict]` and one
line in PROVIDERS. Each person is {full_name, job_title, email, provider_ref}.
Callers check people_allowed() first; this module never decides who may look.

Names and emails never reach logs or traces: the span records the domain, the
roles asked for, the count and the job titles found.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import get_settings
from app.integrations.contacts import fake
from app.tracing import set_tool_result, tool_span

logger = logging.getLogger(__name__)

FindPeople = Callable[[str, list[str]], Awaitable[list[dict[str, Any]]]]

PROVIDERS: dict[str, FindPeople] = {
    "fake": fake.find_people,
}
FIELDS = ("full_name", "job_title", "email", "provider_ref")


def usable(person: dict[str, Any], domain: str) -> bool:
    # Every field present, and the email on the company's own domain.
    if not all(isinstance(person.get(f), str) and person[f] for f in FIELDS):
        return False
    host = person["email"].rpartition("@")[2].lower()
    return host == domain or host.endswith(f".{domain}")


async def find_people(domain: str, roles: list[str]) -> list[dict[str, Any]]:
    name = get_settings().contact_provider
    provider = PROVIDERS[name]
    with tool_span("contacts.lookup", f"{domain}: {', '.join(roles)}") as span:
        span.set_attribute("contacts.provider", name)
        found = await provider(domain, roles)
        people = [{f: p[f] for f in FIELDS} for p in found if usable(p, domain)]
        dropped = len(found) - len(people)
        if dropped:
            logger.warning("Contact provider gave %s unusable people", dropped)
        titles = [p["job_title"] for p in people]
        set_tool_result(span, len(people), {"titles": titles, "dropped": dropped})
    return people
