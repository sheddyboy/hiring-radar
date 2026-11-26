"""Turns the LLM's proposed facts into field values, keeping only facts whose
source we supplied and whose quote is really in that source's text. Every
dropped fact is recorded with a reason, for the trace."""

from datetime import date
from typing import Any

from app.features.companies.enrichment.shapes import EnrichmentFacts, Funding
from app.features.companies.enrichment.size import band_from_headcount
from app.features.companies.website import page_key
from app.features.opportunities.checks import has_contact

MAX_GEOGRAPHIES = 10
MAX_PLACE = 100
# A sector is a short label ("Energy software"), never a sentence.
MAX_SECTOR_CHARS = 40
MAX_SECTOR_WORDS = 5
MIN_QUOTE = 3
MAX_TRACE_QUOTE = 200


def squash(text: str) -> str:
    return " ".join(text.lower().split())


def quoted_source(
    source_url: str, quote: str, sources: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any] | None, str | None]:
    # The hallucination guard. Returns (source, None) or (None, reason).
    # The URL may differ from the one supplied only by "www." or a trailing
    # slash, which LLMs sometimes add.
    source = sources.get(source_url) or next(
        (s for url, s in sources.items() if page_key(url) == page_key(source_url)),
        None,
    )
    if source is None:
        return None, "unknown_source"
    wanted = squash(quote)
    if len(wanted) < MIN_QUOTE or wanted not in squash(source["text"]):
        return None, "quote_not_found"
    return source, None


def evidence_item(source: dict[str, Any], extract: str) -> dict[str, Any]:
    return {
        "source_url": source["url"],
        "source_type": source["type"],
        "extract": extract,
        "published_at": source.get("published_at"),
    }


def funding_date(value: str | None) -> date | None:
    # "2026-10-14" or "2026-10" (first of the month); anything else is dropped.
    if not value:
        return None
    value = value.strip()
    try:
        return date.fromisoformat(value if len(value) > 7 else f"{value}-01")
    except ValueError:
        return None


def funding_note(funding: Funding) -> str | None:
    parts = [p for p in (funding.stage, funding.amount, funding.date) if p]
    return ", ".join(parts) or None


def sector_label(value: str) -> str | None:
    # The label tidied, or None when it is empty, too long or holds a contact.
    label = " ".join(value.split()).strip(" .")
    if not label or len(label) > MAX_SECTOR_CHARS:
        return None
    if len(label.split()) > MAX_SECTOR_WORDS or has_contact(label):
        return None
    return label[0].upper() + label[1:]


def drop(
    found: dict[str, Any], fact: str, source_url: str, quote: str, reason: str
) -> None:
    found["report"]["dropped"].append(
        {
            "fact": fact,
            "source_url": source_url,
            "reason": reason,
            "quote": quote[:MAX_TRACE_QUOTE],
        }
    )


def apply_facts(
    facts: EnrichmentFacts,
    want: set[str],
    sources: dict[str, dict[str, Any]],
    found: dict[str, Any],
) -> None:
    values, refs, evidence = found["values"], found["sources"], found["evidence"]
    funding = facts.funding
    if "funding" in want and funding:
        source, reason = quoted_source(funding.source_url, funding.quote, sources)
        note = funding_note(funding)
        if source and note:
            values["funding_note"] = note
            refs["funding_note"] = source["url"]
            if funding.stage:
                values["funding_stage"] = funding.stage
                refs["funding_stage"] = source["url"]
            if when := funding_date(funding.date):
                values["funding_date"] = when
                refs["funding_date"] = source["url"]
            evidence.append(evidence_item(source, funding.quote))
        else:
            reason = reason or "bad_value"
            drop(found, "funding", funding.source_url, funding.quote, reason)
    headcount = facts.headcount
    if "size_band" in want and headcount:
        source, reason = quoted_source(headcount.source_url, headcount.quote, sources)
        band = band_from_headcount(headcount.employees)
        if source and band:
            values["size_band"] = band
            refs["size_band"] = source["url"]
            found["report"]["size_source"] = "headcount"
            evidence.append(evidence_item(source, headcount.quote))
        else:
            reason = reason or "bad_value"
            drop(found, "headcount", headcount.source_url, headcount.quote, reason)
    if "operating_geographies" in want:
        places: dict[str, str] = {}
        for geo in facts.geographies:
            source, reason = quoted_source(geo.source_url, geo.quote, sources)
            place = " ".join(geo.place.split())[:MAX_PLACE]
            if source is None or not place:
                reason = reason or "bad_value"
                drop(found, f"geography: {place}", geo.source_url, geo.quote, reason)
                continue
            if place.lower() in places or len(places) >= MAX_GEOGRAPHIES:
                continue
            places[place.lower()] = place
            refs.setdefault("operating_geographies", source["url"])
            evidence.append(evidence_item(source, geo.quote))
        if places:
            values["operating_geographies"] = list(places.values())
    sector = facts.sector
    if "sector" in want and sector:
        source, reason = quoted_source(sector.source_url, sector.quote, sources)
        label = sector_label(sector.label)
        if source and label:
            values["sector"] = label
            refs["sector"] = source["url"]
            evidence.append(evidence_item(source, sector.quote))
        else:
            reason = reason or "bad_value"
            drop(found, "sector", sector.source_url, sector.quote, reason)
