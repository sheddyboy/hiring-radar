"""Roles found through web search (slice 19): job boards and agency adverts
that the company's own ATS or careers page may not list. Network only, no
database; refresh stores what this returns.

One Exa search per company (slice 26d), naming the project's target roles;
results dated more than search_role_max_age_days ago or saying the advert is
closed are dropped, undated ones kept (25 Nov review).
Results on the company's
own domains, ATS hosts (read directly by refresh) and blocked sites are dropped,
and a result must name the company. One fast LLM call picks out pages that
advertise a single role; each role must quote its result, or it is dropped.

A search role is never verified_live: it is possibly_live when its result is
dated within search_role_fresh_days, otherwise unverified. Exa dates most
results; Tavily, used until slice 26d, rarely did.

Agency adverts are flagged by rules first (recruiter domains, "our client"
wording). The LLM's posted_by is only used when the rules find nothing."""

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.config import get_settings
from app.features.companies.domains import domain_from_url
from app.features.companies.enrichment.facts import MAX_TRACE_QUOTE, quoted_source
from app.features.companies.evidence import parse_date
from app.features.companies.schemas import MAX_EXTRACT
from app.features.companies.sources import BLOCKED_DOMAINS
from app.features.companies.website import page_key
from app.features.spend import search_budget
from app.features.vacancies.search_prompts import SearchRoleList, extract_search_roles
from app.features.vacancies.sources.common import job
from app.integrations.exa import search as exa_search
from app.integrations.exa.search import SearchResult
from app.integrations.llm import call_llm
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

SOURCE = "search"
# Boards refresh reads directly; a search copy of them adds nothing.
ATS_HOSTS = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "workable.com",
    "teamtailor.com",
)
# Recruitment agencies and executive search firms: an advert on their site is
# theirs, not the employer's.
RECRUITER_DOMAINS = (
    "hays.co.uk",
    "hays.com",
    "michaelpage.co.uk",
    "michaelpage.com",
    "pagepersonnel.co.uk",
    "pageexecutive.com",
    "roberthalf.co.uk",
    "roberthalf.com",
    "robertwalters.co.uk",
    "robertwalters.com",
    "harveynash.co.uk",
    "harveynash.com",
    "morganmckinley.com",
    "morganmckinley.co.uk",
    "spencerogden.com",
    "hudson.com",
    "adecco.co.uk",
    "randstad.co.uk",
    "kornferry.com",
    "heidrick.com",
    "spencerstuart.com",
    "egonzehnder.com",
    "odgersberndtson.com",
    "russellreynolds.com",
)
AGENCY_PHRASES = re.compile(
    r"\b(our client|my client|on behalf of (?:our|a|my) client|recruitment agency"
    r"|acting as an employment agency|we are recruiting for)\b",
    re.I,
)
COUNTS = (
    "searches",
    "search_failures",
    "search_dropped",
    "agency_ads",
    "llm_calls",
    "input_tokens",
    "output_tokens",
)
MAX_TITLE = 200
MAX_SNIPPET = 800


# Titles named in one query: enough for a project's roles and synonyms.
MAX_QUERY_ROLES = 8
# Adverts that say they are closed; the rules drop them before the LLM.
CLOSED_PHRASES = re.compile(
    r"\b(no longer accepting applications|applications are (?:temporarily )?"
    r"(?:paused|closed)|this job is no longer available|job has expired"
    r"|position has been filled)\b",
    re.I,
)


def query(company: dict[str, Any], target_roles: list[str] | None = None) -> str:
    # Exa matches meaning, not quoted keywords, so the advert is described.
    # Naming the project's roles found the Finance Director a generic query
    # missed (25 Nov review); with none, any senior role.
    roles = [r.strip() for r in (target_roles or []) if r.strip()][:MAX_QUERY_ROLES]
    if not roles:
        wanted = "a senior director, head of or lead role"
    elif len(roles) == 1:
        wanted = f"a {roles[0]} role"
    else:
        wanted = f"a {', '.join(roles[:-1])} or {roles[-1]} role"
    return (
        f"Job advert at {company['name']} ({company['domain']}) for {wanted}, "
        "with a job description and how to apply"
    )


def too_old(published: str | None, now: datetime) -> bool:
    # Dated before search_role_max_age_days; an undated result is kept.
    when = parse_date(published) if published else None
    if when is None:
        return False
    oldest = now - timedelta(days=get_settings().search_role_max_age_days)
    return when < oldest


def agency_rule(url: str, text: str) -> str | None:
    # Why the rules call it an agency advert, or None when they can't tell.
    domain = domain_from_url(url)
    if domain in RECRUITER_DOMAINS:
        return f"posted on {domain}"
    match = AGENCY_PHRASES.search(text)
    if match:
        return f'says "{match.group(0).lower()}"'
    return None


def names_company(result: SearchResult, name: str, anchors: list[str]) -> bool:
    text = f"{result.title} {result.content}".lower()
    return name.lower() in text or any(anchor in text for anchor in anchors)


def usable(
    results: list[SearchResult],
    company: dict[str, Any],
    anchors: list[str],
    now: datetime,
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    # Results worth reading, by URL, and how many were dropped and why.
    dropped = {
        "blocked": 0,
        "own_site": 0,
        "ats": 0,
        "other_company": 0,
        "too_old": 0,
        "closed": 0,
    }
    sources: dict[str, dict[str, Any]] = {}
    for result in results:
        domain = domain_from_url(result.url)
        if domain is None or domain in BLOCKED_DOMAINS:
            dropped["blocked"] += 1
        elif domain in anchors:
            dropped["own_site"] += 1
        elif domain in ATS_HOSTS:
            dropped["ats"] += 1
        elif not names_company(result, company["name"], anchors):
            dropped["other_company"] += 1
        elif too_old(result.published_date, now):
            dropped["too_old"] += 1
        elif CLOSED_PHRASES.search(f"{result.title} {result.content}"):
            dropped["closed"] += 1
        elif page_key(result.url) not in {page_key(url) for url in sources}:
            sources[result.url] = {
                "url": result.url,
                "text": f"{result.title}. {result.content}"[:MAX_SNIPPET],
                "published_at": result.published_date,
            }
    return sources, dropped


def status_for(posted_at: datetime | None, now: datetime) -> str:
    fresh = now - timedelta(days=get_settings().search_role_fresh_days)
    return "possibly_live" if posted_at and posted_at >= fresh else "unverified"


def to_jobs(
    reply: SearchRoleList,
    sources: dict[str, dict[str, Any]],
    found: dict[str, Any],
    now: datetime,
) -> None:
    seen: set[str] = set()
    for role in reply.roles:
        source, reason = quoted_source(role.url, role.quote, sources)
        title = " ".join(role.title.split())[:MAX_TITLE]
        if source is None or not title:
            found["report"]["dropped"].append(
                {
                    "url": role.url,
                    "title": title,
                    "quote": role.quote[:MAX_TRACE_QUOTE],
                    "reason": reason or "no_title",
                }
            )
            continue
        key = page_key(source["url"])
        if key in seen:
            continue
        seen.add(key)
        rule = agency_rule(source["url"], source["text"])
        agency = rule is not None or role.posted_by == "agency"
        posted_at = parse_date(source["published_at"])
        found["jobs"].append(
            job(
                source=SOURCE,
                source_job_id=key,
                url=source["url"],
                title=title,
                location=role.location,
                workplace_model=role.workplace_model,
                posted_at=posted_at,
                description_extract=source["text"][:MAX_EXTRACT],
            )
            | {"status": status_for(posted_at, now), "is_agency_ad": agency}
        )
        found["counts"]["agency_ads"] += int(agency)
        found["report"]["kept"].append(
            {
                "url": source["url"],
                "title": title,
                "agency": rule or ("llm says agency" if agency else None),
            }
        )
    found["counts"]["search_dropped"] = len(found["report"]["dropped"])


async def gather(
    company: dict[str, Any],
    anchors: list[str],
    now: datetime,
    budget: dict[str, Any] | None = None,
    target_roles: list[str] | None = None,
) -> dict[str, Any]:
    # Returns {jobs, counts, report, complete}; complete is False when the
    # search or the LLM reply failed, so the company is searched again soon.
    found: dict[str, Any] = {
        "jobs": [],
        "counts": dict.fromkeys(COUNTS, 0),
        "report": {"results": 0, "skipped": {}, "kept": [], "dropped": []},
        "complete": True,
    }
    settings = get_settings()
    if budget is not None and not search_budget.can_search(budget):
        found["report"]["note"] = "budget_skipped"
        found["complete"] = False
        return found
    found["counts"]["searches"] += 1
    try:
        # No publish-date filter: Exa would drop undated pages, and a
        # company's own job page is often undated; too_old() filters instead.
        outcome = await exa_search.search(
            query(company, target_roles),
            num_results=settings.search_roles_results,
            exclude_domains=[*BLOCKED_DOMAINS, *anchors, *ATS_HOSTS],
        )
    except httpx.HTTPError as exc:
        logger.warning("Role search failed: %s", type(exc).__name__)
        found["counts"]["search_failures"] += 1
        found["complete"] = False
        return found
    if budget is not None:
        search_budget.charge(budget, outcome.cost_dollars)
    results = outcome.results
    found["report"]["results"] = len(results)
    sources, found["report"]["skipped"] = usable(results, company, anchors, now)
    if not sources:
        return found
    messages = extract_search_roles(
        company["name"], company["domain"], list(sources.values())
    )
    reply, usage = await call_llm(
        "extract_search_roles", "fast", SearchRoleList, messages
    )
    for key, value in usage.items():
        found["counts"][key] += value
    if reply is None:
        found["complete"] = False
        return found
    to_jobs(reply, sources, found, now)
    return found


async def search_roles(
    company: dict[str, Any],
    anchors: list[str],
    now: datetime | None = None,
    budget: dict[str, Any] | None = None,
    target_roles: list[str] | None = None,
) -> dict[str, Any]:
    with chain_span(
        "refresh.search_roles", f"{company['name']} ({company['domain']})"
    ) as span:
        span.set_attribute("company.id", str(company["id"]))
        found = await gather(
            company, anchors, now or datetime.now(UTC), budget, target_roles
        )
        set_json_output(span, found["report"])
    return found
