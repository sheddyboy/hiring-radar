"""Save scored candidates: company, sources, evidence and the project link.

Upserts only fill blank fields, so a consultant's values survive reruns. A
field a review flag disputes stays blank; the flag holds both values.
"""

from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies import queries as company_queries
from app.features.companies.contact_text import strip_contact_details
from app.features.companies.discovery import gates
from app.features.companies.domains import domain_from_url
from app.features.companies.enrichment import queries as enrichment_queries
from app.features.companies.enrichment.size import band_from_headcount
from app.features.companies.evidence import evidence_rows
from app.features.companies.schemas import CompanyIn
from app.features.vacancies.sources.search import ATS_HOSTS

EXTRACT_CHARS = 500
# Column -> the enrichment keys whose sources back it.
SOURCES_FOR = {
    "hq_location": ("hq_city", "hq_country"),
    "size_band": ("employees",),
    "funding_stage": ("funding_stage",),
    "funding_date": ("funding_date",),
    "operating_geographies": ("operating_countries",),
    "careers_url": ("careers_url",),
}


def careers_url(candidate: dict[str, Any]) -> str | None:
    # The homepage's own careers link first; Exa's only when it is on the
    # company's domain or a known jobs platform.
    if candidate["site"].get("careers_url"):
        return candidate["site"]["careers_url"]
    found = candidate["facts"].get("careers_url")
    host = domain_from_url(found["value"]) if found else None
    if host and (host == candidate["domain"] or host in ATS_HOSTS):
        return found["value"]
    return None


def fact(candidate: dict[str, Any], key: str) -> Any:
    found = candidate["facts"].get(key)
    return found["value"] if found else None


def company_values(candidate: dict[str, Any]) -> dict[str, Any] | None:
    blank = gates.blanked_fields(candidate["flags"])
    place = ", ".join(
        str(v) for v in (fact(candidate, "hq_city"), fact(candidate, "hq_country")) if v
    )
    employees = fact(candidate, "employees")
    values = {
        "name": candidate["name"],
        "domain": candidate["domain"],
        "website": candidate["site"]["home"]["url"],
        "summary": strip_contact_details(candidate["description"]) or None,
        "hq_location": place or None,
        "size_band": band_from_headcount(employees) if employees else None,
        "funding_stage": fact(candidate, "funding_stage"),
        "funding_date": fact(candidate, "funding_date"),
        "operating_geographies": fact(candidate, "operating_countries"),
        "careers_url": careers_url(candidate),
        "companies_house_number": candidate.get("companies_house_number"),
    }
    for field in blank:
        values[field] = None
    try:
        return CompanyIn.model_validate(values).model_dump(exclude_none=True)
    except ValidationError:
        return None


def field_sources(
    candidate: dict[str, Any], values: dict[str, Any], existing: dict | None
) -> dict[str, str]:
    # Only for fields this save fills, from each fact's first kept reference.
    sources: dict[str, str] = {}
    for column, keys in SOURCES_FOR.items():
        if column not in values or (existing and existing.get(column)):
            continue
        if column == "careers_url" and values[column] == candidate["site"].get(
            "careers_url"
        ):
            sources[column] = candidate["site"]["home"]["url"]
            continue
        refs = [u for k in keys for u in candidate["facts"].get(k, {}).get("refs", [])]
        if refs:
            sources[column] = refs[0]
    return sources


def fact_evidence(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    # One row per reference: the company's own pages are website evidence,
    # anything else Exa found is search evidence. Never page text.
    rows = list(candidate["evidence"])
    for key, found in candidate["facts"].items():
        value = found["value"]
        text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
        extract = f"{key.replace('_', ' ')}: {text}. {found['reasoning']}".strip()
        for url in found["refs"]:
            own = domain_from_url(url) == candidate["domain"]
            rows.append(
                {
                    "source_url": url,
                    "source_type": "website" if own else "search",
                    "extract": extract[:EXTRACT_CHARS],
                    "published_at": None,
                }
            )
    return rows


async def save_candidate(
    conn: AsyncConnection, run: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    # Returns {"outcome", "company_id", "created", "evidence"}.
    org_id, project_id = run["org_id"], run["project_id"]
    values = company_values(candidate)
    if values is None:
        return {"outcome": "invalid"}
    company, created = await company_queries.upsert_company(conn, org_id, values)
    sources = field_sources(candidate, values, candidate.get("existing"))
    if sources:
        await enrichment_queries.fill_company_fields(
            conn, org_id, company["id"], {}, sources, stamp=False
        )
    if candidate.get("redirect_from"):
        # Skipped when the old domain is already another company or alias.
        if not await company_queries.find_company_by_domain(
            conn, org_id, candidate["redirect_from"]
        ):
            await company_queries.add_alias(
                conn, org_id, company["id"], candidate["redirect_from"], "redirect"
            )
    linked = await company_queries.link_project_company(
        conn,
        org_id,
        project_id,
        company["id"],
        "ai",
        candidate["fit_score"],
        candidate["fit_reasons"],
        exa_item_id=candidate["exa_item_id"],
        review_flags=candidate["flags"],
    )
    stored = await company_queries.add_evidence(
        conn, org_id, company["id"], evidence_rows(fact_evidence(candidate))
    )
    return {
        "outcome": "saved" if linked else "already_in_project",
        "company_id": str(company["id"]),
        "created": created,
        "evidence": stored,
    }
