"""Turns data.json into table rows for one demo org.

Plain functions, no database: seed.py inserts what build_rows() returns, and
tests check it without a connection. Dates in data.json are "days ago", so the
demo always looks current. Every URL is on a reserved .example domain.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.features.demo.feeds import job_id, parse_job
from app.features.demo.history import run_rows
from app.features.demo.pipeline import add_candidates, add_opportunities
from app.features.vacancies.matching import allowed_levels, rule_reason, seniority
from app.features.vacancies.scoring import filtered_row

DATA_PATH = Path(__file__).with_name("data.json")

# The tables build_rows() fills, in insert order (parents first).
TABLES = (
    "org_settings",
    "targeting_templates",
    "exclusions",
    "projects",
    "project_members",
    "companies",
    "company_aliases",
    "project_companies",
    "vacancies",
    "project_vacancies",
    "vacancy_events",
    "evidence",
    "company_signals",
    "runs",
    "run_events",
    "exa_calls",
    "company_research",
    "contacts",
    "opportunities",
    "opportunity_events",
    "candidates",
    "opportunity_candidates",
    "tasks",
    "outreach_messages",
    "audit_log",
)

# Company fields whose source is the about page.
SOURCED_FIELDS = ("hq_location", "size_band", "funding_note", "operating_geographies")

DIMENSION_OFFSETS = {
    "sector": 6,
    "role_fit": 2,
    "location": 3,
    "seniority": 0,
    "commercial": -2,
    "agency_demand": -5,
}


def load_data() -> dict[str, Any]:
    return json.loads(DATA_PATH.read_text())


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clamp(score: int) -> int:
    return max(0, min(100, score))


def dimensions(s: dict, vacancy: dict, company: dict) -> list[dict[str, Any]]:
    # Each part is the overall plus a fixed offset, unless data.json gives the
    # part that holds the overall down ("parts": {name: [score, reason]}).
    score = s["score"]
    reasons = {
        "sector": f"{company['sector']} is in the project's sectors",
        "role_fit": f"{vacancy['title']} against the project's target roles",
        "location": f"{vacancy['location']} against the project's locations",
        "seniority": f"{seniority(vacancy['title']).title()} level against the targets",
        "commercial": "Senior hire central to the business"
        if score >= 70
        else "A narrower assignment",
        "agency_demand": "Senior specialist hire, likely to use a search firm"
        if score >= 70
        else "Could be filled in-house",
    }
    parts = {
        d: (clamp(score + offset), reasons[d])
        for d, offset in DIMENSION_OFFSETS.items()
    } | {d: tuple(part) for d, part in s.get("parts", {}).items()}
    return [
        {"dimension": d, "score": part[0], "reason": part[1]}
        for d, part in parts.items()
    ]


def build_rows(
    data: dict[str, Any], org_id: UUID, owner_id: UUID, now: datetime | None = None
) -> dict[str, list[dict[str, Any]]]:
    now = now or datetime.now(UTC)

    def ago(days: float) -> datetime:
        return now - timedelta(days=days)

    rows: dict[str, list[dict[str, Any]]] = {t: [] for t in TABLES}
    base = {"org_id": org_id}

    def audit(entity: str, entity_id: UUID, action: str, when: datetime, **kw: Any):
        rows["audit_log"].append(
            base
            | {"actor_id": owner_id, "entity": entity, "entity_id": entity_id}
            | {"action": action, "before": kw.get("before"), "after": kw.get("after")}
            | {"created_at": when}
        )

    rows["org_settings"].append(
        base | data["org_settings"] | {"updated_by": owner_id, "updated_at": ago(30)}
    )
    for template in data["templates"]:
        rows["targeting_templates"].append(
            base | template | {"id": uuid4(), "created_by": owner_id}
        )
    for i, exclusion in enumerate(data["exclusions"]):
        row = base | exclusion | {"id": uuid4(), "created_by": owner_id}
        rows["exclusions"].append(row | {"created_at": ago(40 - i)})
        audit("exclusion", row["id"], "create", ago(40 - i), after=exclusion)

    projects: dict[str, dict[str, Any]] = {}
    for p in data["projects"]:
        created = ago(p["days_ago"])
        row = base | {
            "id": uuid4(),
            "name": p["name"],
            "owner_id": owner_id,
            "target_volume": p["target_volume"],
            "criteria": p["criteria"],
            "created_at": created,
            "updated_at": created,
        }
        projects[p["key"]] = row
        rows["projects"].append(row)
        rows["project_members"].append(
            base | {"project_id": row["id"], "profile_id": owner_id, "role": "owner"}
        )
        audit("project", row["id"], "create", created, after={"name": p["name"]})

    companies: dict[str, dict[str, Any]] = {}
    for index, c in enumerate(data["companies"]):
        c = c | {"index": index}
        companies[c["key"]] = add_company(rows, base, c, projects, owner_id, ago, audit)

    candidates = add_candidates(rows, base, data["candidates"], owner_id, ago)
    add_opportunities(
        rows,
        base,
        data["opportunities"],
        projects,
        companies,
        candidates,
        data["sender"],
        owner_id,
        ago,
        audit,
    )
    research = data["research"]
    run_rows(rows, base, data["runs"], projects, companies, research, owner_id, ago)
    return rows


def add_company(rows, base, c, projects, owner_id, ago, audit) -> dict[str, Any]:
    site = f"https://{c['domain']}"
    about = f"{site}/about"
    # Found when its first project was set up.
    created = min(projects[k]["created_at"] for k in c["links"]) + timedelta(hours=2)
    company = base | {
        "id": uuid4(),
        "name": c["name"],
        "domain": c["domain"],
        "website": f"{site}/",
        "hq_location": c["hq_location"],
        "sector": c["sector"],
        "summary": c["summary"],
        "size_band": c["size_band"],
        "funding_note": c["funding_note"],
        "funding_stage": c["funding_stage"],
        "funding_date": ago(c["funding_days_ago"]).date()
        if c["funding_days_ago"] is not None
        else None,
        "operating_geographies": c["geographies"],
        "careers_url": f"{site}/careers" if c["ats"] else None,
        "ats_provider": c["ats"],
        "ats_board": c["key"] if c["ats"] else None,
        "ats_origin": "detected" if c["ats"] else None,
        "field_sources": {f: about for f in SOURCED_FIELDS},
        "enriched_at": ago(30),
        "last_refreshed_at": ago(1) if c["ats"] else None,
        # Due for "Check news" (SIGNALS_RECHECK_DAYS is 6).
        "signals_checked_at": ago(8),
        "created_at": created,
        "updated_at": ago(1),
    }
    rows["companies"].append(company)
    rows["evidence"].append(
        base
        | {"id": uuid4(), "company_id": company["id"], "vacancy_id": None}
        | {"source_url": about, "source_type": "website", "extract": c["summary"]}
        | {"published_at": None}
    )
    for alias in c.get("aliases", []):
        rows["company_aliases"].append(
            base
            | {"company_id": company["id"], "alias_domain": alias["domain"]}
            | {"kind": alias["kind"]}
        )
    for key, link in c["links"].items():
        project = projects[key]
        added = project["created_at"] + timedelta(hours=2)
        approved = link["status"] in ("monitoring", "priority", "researching")
        rows["project_companies"].append(
            base
            | {"project_id": project["id"], "company_id": company["id"]}
            | {"status": link["status"], "fit_score": link["fit"]}
            | {
                "fit_reasons": [
                    {"reason": r, "evidence_url": about} for r in link["reasons"]
                ],
                "added_by": link["added_by"],
                "approved_by": owner_id if approved else None,
                "review_flags": link.get("flags", []),
                "created_at": added,
                "updated_at": added,
            }
        )
        if link["status"] != "new":
            audit(
                "project_company",
                company["id"],
                "update_status",
                added + timedelta(days=1),
                before={"status": "new", "project_id": str(project["id"])},
                after={"status": link["status"], "project_id": str(project["id"])},
            )
    for n, v in enumerate(c["vacancies"]):
        add_vacancy(rows, base, company, c, v, n, projects, ago, audit)
    for s in c["signals"]:
        add_signal(rows, base, company, s, ago)
    return company


def ats_job(c: dict, v: dict, n: int, ago) -> dict[str, Any]:
    # The role as the company's feed lists it (feeds.py); n counts from 0.
    return {
        "id": job_id(c["ats"], c["index"], n + 1),
        "title": v["title"],
        "url": f"https://careers.{c['domain']}/jobs/{slug(v['title'])}-{n + 1}",
        "location": v["location"],
        "workplace": v["workplace"],
        "extract": v["extract"],
        "posted": ago(v["days"]),
    }


def job_fields(c: dict, v: dict, n: int, ago) -> dict[str, Any]:
    # ATS roles go through the real parser, so a replayed refresh matches them.
    if v.get("source", "") != "search":
        found = parse_job(c["ats"], ats_job(c, v, n, ago))
    else:
        found = {
            "source": "search",
            "source_job_id": f"demo-search-{c['index']:02d}-{n + 1:02d}",
            "url": f"https://{v['site']}/jobs/{c['key']}-{slug(v['title'])}-{n + 1}",
            "title": v["title"],
            "location": v["location"],
            "workplace_model": v["workplace"],
            "employment_type": "Full-time",
            "posted_at": ago(v["days"]),
            "closes_at": None,
            "description_extract": v["extract"],
        }
    return found | {"seniority": seniority(found["title"])}


def project_score(vacancy, criteria, s, v, c) -> dict[str, Any]:
    # The app's own rules first (scoring.filtered_row), as a real refresh
    # would; a closed role is judged as it was while live.
    judged = (
        vacancy | {"status": "verified_live"}
        if vacancy["status"] == "closed"
        else vacancy
    )
    rule = rule_reason(judged, allowed_levels(criteria), criteria)
    if rule:
        row = filtered_row(vacancy, rule)
        return {
            k: row[k] for k in ("relevance_score", "score_dimensions", "score_reasons")
        }
    return {
        "relevance_score": s["score"],
        "score_dimensions": dimensions(s, v, c),
        "score_reasons": [{"reason": s["why"], "evidence_url": vacancy["url"]}],
    }


def add_vacancy(rows, base, company, c, v, n, projects, ago, audit) -> None:
    found = job_fields(c, v, n, ago)
    source, url = found["source"], found["url"]
    seen = ago(v["days"])
    live = v["status"] == "verified_live"
    vacancy = base | {
        "id": uuid4(),
        "company_id": company["id"],
        **found,
        "first_seen_at": seen,
        "last_verified_at": ago(1) if live else None,
        "last_seen_at": ago(v["days"] / 2 if v["status"] == "closed" else 1),
        "changed_at": seen,
        "status": v["status"],
        "is_agency_ad": bool(v.get("agency")),
        "created_at": seen,
        "updated_at": ago(1),
    }
    rows["vacancies"].append(vacancy)
    rows["evidence"].append(
        base
        | {"id": uuid4(), "company_id": company["id"], "vacancy_id": vacancy["id"]}
        | {"source_url": url, "source_type": "search" if source == "search" else "ats"}
        | {"extract": v["extract"], "published_at": seen}
    )
    event = base | {"vacancy_id": vacancy["id"], "actor_id": None}
    rows["vacancy_events"].append(
        event
        | {"kind": "first_seen", "data": {"by": source, "title": v["title"]}}
        | {"created_at": seen}
    )
    if live:
        rows["vacancy_events"].append(
            event | {"kind": "verified", "data": {}, "created_at": ago(1)}
        )
    if v["status"] == "closed":
        rows["vacancy_events"].append(
            event | {"kind": "closed", "data": {}, "created_at": ago(v["days"] / 2)}
        )
    for key, s in v["scores"].items():
        own = bool(s.get("own_role"))
        score = project_score(vacancy, projects[key]["criteria"], s, v, c)
        rows["project_vacancies"].append(
            base
            | {"project_id": projects[key]["id"], "vacancy_id": vacancy["id"]}
            | score
            | {
                "own_role": own,
                "review_status": s.get("review", "new"),
                # Rechecked on the last refresh, after the seeded news, so
                # the first replayed refresh rescores nothing.
                "scored_at": ago(1),
                "created_at": seen,
                "updated_at": seen,
            }
        )
        if own:
            audit(
                "project_vacancy",
                vacancy["id"],
                "update",
                ago(max(v["days"] - 1, 0.5)),
                before={"project_id": str(projects[key]["id"]), "own_role": False},
                after={"project_id": str(projects[key]["id"]), "own_role": True},
            )


def add_signal(rows, base, company, s, ago) -> None:
    url = f"https://{s['site']}/{slug(s['summary'])[:60]}"
    published = ago(s["days"])
    evidence_id = uuid4()
    rows["evidence"].append(
        base
        | {"id": evidence_id, "company_id": company["id"], "vacancy_id": None}
        | {"source_url": url, "source_type": "news", "extract": s["summary"]}
        | {"published_at": published}
    )
    rows["company_signals"].append(
        base
        | {"id": uuid4(), "company_id": company["id"], "kind": s["kind"]}
        | {"summary": s["summary"], "published_at": published, "source_url": url}
        | {"evidence_id": evidence_id, "created_at": published + timedelta(days=1)}
    )
