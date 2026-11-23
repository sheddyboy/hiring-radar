"""Reads the company's own website for enrichment: the homepage plus a fixed
list of pages most sites have (about, contact, careers, press, legal). The
pages feed the LinkedIn link, the company number and legal names, and their
text goes to the facts call as own-site sources.

When no facts call is needed (only LinkedIn or the company number), the cheap
discovery path is used: homepage plus up to two fixed pages."""

import asyncio
import logging
from typing import Any
from urllib.parse import urljoin

from app.config import get_settings
from app.features.companies.website import (
    fetch_page,
    find_site_facts,
    main_text,
    new_facts,
    page_key,
    read_page,
    same_site,
)

logger = logging.getLogger(__name__)

# Tried in this order; the first enrich_max_pages that load are read.
SITE_PAGES = (
    "/about",
    "/about-us",
    "/company",
    "/contact",
    "/careers",
    "/press",
    "/news",
    "/legal",
)
# Pages fetched at once from one site.
SITE_CONCURRENCY = 2


async def read_site(
    company: dict[str, Any], want: set[str], need_number: bool, found: dict[str, Any]
) -> dict[str, Any] | None:
    # The 16a site facts plus texts: [{url, text}] of the pages read. None when
    # the homepage does not load. The trace gets each path tried, whether it
    # loaded, and how much text it gave.
    domain = company["domain"]
    need_linkedin = "linkedin_url" in want
    tried: list[dict[str, Any]] = []
    found["report"]["website"]["site_pages"] = tried
    if not want - {"linkedin_url"}:
        facts = await find_site_facts(domain, need_linkedin, need_number)
        if facts is not None:
            facts["texts"] = []
        return facts

    settings = get_settings()
    home = await fetch_page(f"https://{domain}")
    if home is None:
        return None
    facts = new_facts(home, domain)
    facts["home"]["text"] = main_text(home["html"], settings.enrich_page_chars)
    facts["texts"] = []
    read_page(facts, home, need_linkedin, need_number)

    # Redirects can land two paths on one page, or back on the homepage.
    seen = {page_key(home["url"])}
    for start in range(0, len(SITE_PAGES), SITE_CONCURRENCY):
        if len(facts["texts"]) >= settings.enrich_max_pages:
            break
        paths = SITE_PAGES[start : start + SITE_CONCURRENCY]
        pages = await asyncio.gather(
            *(fetch_page(urljoin(home["url"], path)) for path in paths)
        )
        for path, page in zip(paths, pages, strict=True):
            entry: dict[str, Any] = {"path": path, "loaded": False, "chars": 0}
            tried.append(entry)
            if page is None or not same_site(page, home["url"]):
                continue
            if page_key(page["url"]) in seen:
                entry["duplicate_of"] = page["url"]
                continue
            if len(facts["texts"]) >= settings.enrich_max_pages:
                continue
            seen.add(page_key(page["url"]))
            facts["pages"].append(page["url"])
            read_page(facts, page, need_linkedin, need_number)
            text = main_text(page["html"], settings.enrich_page_chars)
            facts["texts"].append({"url": page["url"], "text": text})
            entry.update(loaded=True, chars=len(text))
    return facts
