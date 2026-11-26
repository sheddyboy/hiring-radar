"""Fictional company websites in demo replay mode, built from data.json.

Discovery's site gate and enrichment read a company's own pages, so each demo
company answers on its .example domain: a home page, an about page and a
careers page that links its job board. Each fact is one fixed sentence, so a
replayed enrichment can quote it exactly. No LinkedIn links and no company
numbers, as in the seed.
"""

from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

PAGES = ("/", "/about", "/careers")
# A headcount inside each size band, for the "team of N" sentence.
BAND_HEADCOUNT = {
    "1-10 employees": 8,
    "11-50 employees": 30,
    "51-200 employees": 120,
    "201-500 employees": 320,
    "501-1000 employees": 700,
    "1001-5000 employees": 1800,
}
# The job board link each ATS's careers page carries (vacancies/sources/detect).
BOARD_URLS = {
    "greenhouse": "https://boards.greenhouse.io/{key}",
    "lever": "https://jobs.lever.co/{key}",
    "ashby": "https://jobs.ashbyhq.com/{key}",
    "workable": "https://apply.workable.com/{key}/",
    "teamtailor": "https://{key}.teamtailor.com/jobs",
}


def headcount(c: dict[str, Any]) -> int | None:
    return BAND_HEADCOUNT.get(c.get("size_band") or "")


def funding_date(c: dict[str, Any]) -> datetime:
    return datetime.now(UTC) - timedelta(days=c.get("funding_days_ago", 365))


def team_sentence(c: dict[str, Any]) -> str | None:
    n = headcount(c)
    return f"We are a team of {n} people." if n else None


def hq_sentence(c: dict[str, Any]) -> str:
    return f"Our headquarters are in {c['hq_location']}."


def funding_sentence(c: dict[str, Any]) -> str | None:
    stage = c.get("funding_stage") or ""
    if stage.startswith("Series") or stage == "Seed":
        month = funding_date(c).strftime("%B %Y")
        return f"In {month} we raised our {stage} round."
    if stage.startswith("Private equity"):
        return "We are backed by a private equity investor."
    return None


def places_sentence(c: dict[str, Any]) -> str | None:
    places = c.get("geographies") or []
    return f"We serve customers in {', '.join(places)}." if places else None


def page(c: dict[str, Any], title: str, sentences: list[str | None]) -> str:
    body = "".join(f"<p>{escape(s)}</p>" for s in sentences if s)
    nav = '<a href="/about">About</a> <a href="/careers">Careers</a>'
    return (
        "<!doctype html><html><head>"
        f"<title>{escape(title)}</title>"
        f'<meta name="description" content="{escape(c["summary"])}">'
        f"</head><body><nav>{nav}</nav><main><h1>{escape(c['name'])}</h1>"
        f"{body}</main><footer>© {datetime.now(UTC).year} {escape(c['name'])}"
        "</footer></body></html>"
    )


def careers(c: dict[str, Any]) -> str:
    template = BOARD_URLS.get(c.get("ats") or "")
    roles = [v["title"] for v in c.get("vacancies", []) if v["status"] != "closed"]
    lines: list[str | None] = [f"Join {c['name']}."]
    lines += [f"We are hiring: {title}." for title in roles]
    html = page(c, f"Careers at {c['name']}", lines)
    if template:
        link = template.format(key=c["key"])
        anchor = f'<a href="{link}">See all open roles</a>'
        html = html.replace("</main>", anchor + "</main>")
    return html


def site_page(c: dict[str, Any], path: str) -> str | None:
    # The page's HTML, or None for a path the site does not have.
    path = path.rstrip("/") or "/"
    if path == "/":
        lines = [c["summary"], hq_sentence(c), team_sentence(c)]
        return page(c, f"{c['name']}: {c['summary']}", lines)
    if path == "/about":
        lines = [
            c["summary"],
            hq_sentence(c),
            team_sentence(c),
            funding_sentence(c),
            places_sentence(c),
        ]
        return page(c, f"About {c['name']}", lines)
    if path == "/careers":
        return careers(c)
    return None
