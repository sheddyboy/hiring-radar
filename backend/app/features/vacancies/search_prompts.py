"""Prompt and output shapes for reading job adverts out of search results."""

from typing import Any, Literal

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel


# OpenAI strict structured outputs need every field required.
class SearchRole(BaseModel):
    url: str
    title: str
    location: str | None
    workplace_model: Literal["onsite", "hybrid", "remote"] | None
    # Who posted it, as far as the page says: the company or an agency.
    posted_by: Literal["employer", "agency", "unknown"]
    quote: str


class SearchRoleList(BaseModel):
    roles: list[SearchRole]


def extract_search_roles(
    name: str, domain: str, results: list[dict[str, Any]]
) -> list[BaseMessage]:
    blocks = [f"URL: {r['url']}\n{r['text']}" for r in results]
    return [
        SystemMessage(
            "You read web search results for an executive search firm and list "
            "job adverts for open roles at one company. Rules:\n"
            "- Only a page that advertises one role at this company counts. Skip "
            "pages listing many jobs, company profiles, salary pages, news and "
            "roles at other companies.\n"
            "- url exactly as given. title: the role's title as advertised, "
            "without the company name or location.\n"
            "- location and workplace_model only when the result states them.\n"
            "- posted_by: agency when a recruitment agency or search firm posted "
            "it for an unnamed or named client; employer when the company's own "
            "advert is shown; unknown otherwise.\n"
            "- quote: words copied exactly from that result that name the role.\n"
            "- Return an empty list when no result is a single advert. Never guess."
        ),
        HumanMessage(
            f"Company: {name} ({domain})\n\nResults:\n\n" + "\n\n".join(blocks)
        ),
    ]
