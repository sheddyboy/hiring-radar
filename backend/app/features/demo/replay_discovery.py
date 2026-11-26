"""Replayed LLM answers for discovery and enrichment (slice 27c).

Used when DEMO_MODE=replay without DEMO_LIVE_LLM (the hosted demo). The plan
is built from the project criteria in the prompt; fit scores from each
company's data.json fields; enrichment facts quote the fixed sentences the
demo company's own pages print (sites.py), so the app's quote checks pass.
"""

import re
from typing import Any

from app.features.demo.replay_http import company_by
from app.features.demo.sites import (
    funding_date,
    funding_sentence,
    headcount,
    places_sentence,
    team_sentence,
)

CRITERIA_LINE = re.compile(r"^([A-Z][\w ]+?): (.+)$", re.MULTILINE)
DOMAIN_LINE = re.compile(r"^Domain: (\S+)$", re.MULTILINE)
COMPANY_LINE = re.compile(r"^Company: .+ \((\S+)\)$", re.MULTILINE)
SOURCE_BLOCK = re.compile(r"^URL: (\S+)\n(.*?)(?=\n\nURL: |\Z)", re.MULTILINE | re.S)
NUMBER = re.compile(r"\d[\d,]*")
COUNTRY_NAMES = {"uk": "the United Kingdom", "united kingdom": "the United Kingdom"}
ENRICH_STAGES = {"Private equity backed": "Private equity"}


def criteria_fields(text: str) -> dict[str, str]:
    # "Label: value" lines after "Project criteria:" (projects.criteria).
    tail = text.split("Project criteria:", 1)[-1].split("\n\nCompanies:", 1)[0]
    return {label: value for label, value in CRITERIA_LINE.findall(tail)}


def listed(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def discovery_plan(text: str) -> dict[str, Any]:
    fields = criteria_fields(text)
    sectors = listed(fields.get("Sectors"))
    places = [COUNTRY_NAMES.get(p.lower(), p) for p in listed(fields.get("Locations"))]
    sizes = [
        int(n.replace(",", "")) for n in NUMBER.findall(fields.get("Company sizes", ""))
    ]
    stages = listed(fields.get("Funding stages"))
    query = fields.get("Description") or f"{', '.join(sectors)} companies"
    criteria = []
    if places:
        criteria.append(
            {
                "description": "Company's headquarters and main base of operations "
                f"is in {' or '.join(places)}.",
                "checks": "hq",
            }
        )
    if sectors:
        criteria.append(
            {
                "description": f"Company operates in {', '.join(sectors)}.",
                "checks": "sector",
            }
        )
    if len(sizes) >= 2:
        criteria.append(
            {
                "description": f"Company has between {min(sizes)} and {max(sizes)} "
                "employees.",
                "checks": "size",
            }
        )
    if stages:
        criteria.append(
            {
                "description": "Company's latest funding round was "
                f"{' or '.join(stages)}, announced within the last three years.",
                "checks": "funding",
            }
        )
    return {"query": query, "criteria": criteria}


def fit(c: dict[str, Any], fields: dict[str, str], flagged: bool) -> int:
    score = 62
    if (c.get("funding_stage") or "") in listed(fields.get("Funding stages")):
        score += 12
    if c["hq_location"].endswith("United Kingdom"):
        score += 8
    if c.get("vacancies"):
        score += 8
    return score - (20 if flagged else 0)


def score_fit(text: str) -> dict[str, Any]:
    fields = criteria_fields(text)
    blocks = text.split("\n\nDomain: ")[1:]
    scores = []
    for block in blocks:
        domain = block.split("\n", 1)[0].strip()
        c = company_by("domain", domain)
        if c is None:
            continue
        about = f"https://{domain}/about"
        evidence = about if about in block else None
        reasons = [
            {"reason": f"{c['hq_location']}: {c['summary']}", "evidence_url": evidence},
            {
                "reason": f"{c['sector']} company at {c['funding_stage']}, "
                f"{c['size_band']}.",
                "evidence_url": evidence,
            },
        ]
        flagged = "Needs review" in block
        if flagged:
            reasons.append(
                {
                    "reason": "Exa contradicts itself on a fact; check it.",
                    "evidence_url": None,
                }
            )
        scores.append(
            {"domain": domain, "score": fit(c, fields, flagged), "reasons": reasons}
        )
    return {"scores": scores}


def source_with(sources: dict[str, str], sentence: str | None) -> str | None:
    # The first source URL whose text holds the sentence.
    if not sentence:
        return None
    return next((url for url, body in sources.items() if sentence in body), None)


def enrich_company(text: str) -> dict[str, Any]:
    found = COMPANY_LINE.search(text)
    c = company_by("domain", found.group(1)) if found else None
    if c is None:
        return {"funding": None, "headcount": None, "geographies": [], "sector": None}
    sources = {url: body for url, body in SOURCE_BLOCK.findall(text)}
    out: dict[str, Any] = {
        "funding": None,
        "headcount": None,
        "geographies": [],
        "sector": None,
    }
    sentence = funding_sentence(c)
    url = source_with(sources, sentence)
    if url and sentence:
        stage = c.get("funding_stage") or ""
        out["funding"] = {
            "stage": ENRICH_STAGES.get(stage, stage),
            "amount": None,
            "date": funding_date(c).strftime("%Y-%m") if "Series" in stage else None,
            "source_url": url,
            "quote": sentence,
        }
    sentence = team_sentence(c)
    url = source_with(sources, sentence)
    if url and sentence:
        out["headcount"] = {
            "employees": headcount(c),
            "source_url": url,
            "quote": sentence,
        }
    sentence = places_sentence(c)
    url = source_with(sources, sentence)
    if url and sentence:
        out["geographies"] = [
            {"place": place, "source_url": url, "quote": sentence}
            for place in c.get("geographies") or []
        ]
    # The summary sentence every demo site prints says what the company does.
    url = source_with(sources, c["summary"])
    if url:
        out["sector"] = {"label": c["sector"], "source_url": url, "quote": c["summary"]}
    return out
