from typing import Any

import pytest

from app.config import get_settings
from app.features.companies.enrichment import site_pages

SITE = "https://acme.co.uk"
HOME = (
    "<html><head><title>Acme</title></head><body><p>Payments.</p>"
    "<footer>&copy; 2026 Acme Payments Limited</footer></body></html>"
)
ABOUT = (
    "<body><nav>Menu</nav><main>We are 40 people in London.</main>"
    '<footer><a href="https://www.linkedin.com/company/acme">LinkedIn</a>'
    "Registered in England and Wales, company no. 12345678.</footer></body>"
)
WANT = {"funding", "size_band", "operating_geographies", "linkedin_url"}


def company() -> dict[str, Any]:
    return {"id": "c1", "name": "Acme", "domain": "acme.co.uk"}


def found() -> dict[str, Any]:
    return {"report": {"website": {}}}


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    w: dict[str, Any] = {
        "pages": {
            SITE: HOME,
            f"{SITE}/about": ABOUT,
            f"{SITE}/press": "<main>Acme raised a $5m seed.</main>",
        },
        # Path -> final URL, for redirects.
        "redirects": {},
        "seen": [],
        "cheap_calls": [],
    }

    async def fetch_page(url):
        w["seen"].append(url)
        final = w["redirects"].get(url, url)
        page = w["pages"].get(final)
        return {"url": final, "html": page} if page is not None else None

    async def find_site_facts(domain, need_linkedin, need_number):
        w["cheap_calls"].append((domain, need_linkedin, need_number))
        return {"home": {"url": SITE}, "pages": [SITE]}

    monkeypatch.setattr(site_pages, "fetch_page", fetch_page)
    monkeypatch.setattr(site_pages, "find_site_facts", find_site_facts)
    return w


async def test_fixed_pages_are_read(web) -> None:
    f = found()
    site = await site_pages.read_site(company(), WANT, True, f)
    assert web["seen"] == [SITE] + [f"{SITE}{p}" for p in site_pages.SITE_PAGES]
    assert site["texts"] == [
        {"url": f"{SITE}/about", "text": "We are 40 people in London."},
        {"url": f"{SITE}/press", "text": "Acme raised a $5m seed."},
    ]
    # The homepage keeps its own text; facts come from every page read.
    assert site["home"]["text"] == "Payments. © 2026 Acme Payments Limited"
    assert site["linkedin_links"] == ["https://www.linkedin.com/company/acme"]
    assert site["numbers"] == ["12345678"]
    assert site["number_page_url"] == f"{SITE}/about"
    assert site["legal_names"] == ["Acme Payments Limited"]
    tried = f["report"]["website"]["site_pages"]
    assert tried[0] == {"path": "/about", "loaded": True, "chars": 27}
    assert tried[1] == {"path": "/about-us", "loaded": False, "chars": 0}
    assert [t["path"] for t in tried if t["loaded"]] == ["/about", "/press"]


async def test_reading_stops_once_enough_pages_loaded(web, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "enrich_max_pages", 1)
    await site_pages.read_site(company(), WANT, False, found())
    # Fetched two at a time: /about loads, so nothing after that pair.
    assert web["seen"] == [SITE, f"{SITE}/about", f"{SITE}/about-us"]


async def test_redirects_to_one_page_are_read_once(web) -> None:
    web["redirects"] = {f"{SITE}/about-us": f"{SITE}/about", f"{SITE}/news": SITE}
    f = found()
    site = await site_pages.read_site(company(), WANT, False, f)
    assert [t["url"] for t in site["texts"]] == [f"{SITE}/about", f"{SITE}/press"]
    tried = {t["path"]: t for t in f["report"]["website"]["site_pages"]}
    assert tried["/about-us"]["duplicate_of"] == f"{SITE}/about"
    assert tried["/news"]["duplicate_of"] == SITE


async def test_redirects_off_the_site_are_skipped(web) -> None:
    web["redirects"] = {f"{SITE}/careers": "https://jobs.example.com/acme"}
    web["pages"]["https://jobs.example.com/acme"] = "<main>Jobs</main>"
    site = await site_pages.read_site(company(), WANT, False, found())
    assert all("jobs.example.com" not in t["url"] for t in site["texts"])


async def test_only_linkedin_or_number_takes_the_cheap_path(web) -> None:
    f = found()
    site = await site_pages.read_site(company(), {"linkedin_url"}, True, f)
    assert web["cheap_calls"] == [("acme.co.uk", True, True)]
    assert site["texts"] == []
    assert f["report"]["website"]["site_pages"] == []


async def test_site_that_does_not_load(web) -> None:
    del web["pages"][SITE]
    assert await site_pages.read_site(company(), WANT, True, found()) is None
