"""Find a company's careers page from the links on its own site. No LLM, no
guessing: only a link the site itself carries counts.

Best first: a link to an ATS board refresh can read, then a page on another
job site or a same-site page or subdomain named like a careers page, then a
same-site link whose text says careers."""

import html
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

from app.features.companies.domains import domain_from_url
from app.features.vacancies.sources.detect import detect_from_url

ANCHOR_RE = re.compile(
    r"""<a\b[^>]*?\bhref\s*=\s*("[^"]*"|'[^']*')[^>]*>(.*?)</a>""", re.I | re.S
)
TAG_RE = re.compile(r"<[^>]+>")
# Path segments and subdomains that name a careers page.
CAREER_WORDS = {"careers", "career", "jobs", "join-us", "work-with-us", "vacancies"}
CAREER_HOSTS = ("careers.", "jobs.")
# Other job sites. A link to one is still the company's careers page, and its
# JSON-LD may list the roles. Workable and Teamtailor are readable boards when
# a link names the account; the rest only count here.
OTHER_ATS_HOSTS = (
    "apply.workable.com",
    "teamtailor.com",
    "personio.de",
    "personio.com",
    "recruitee.com",
    "bamboohr.com",
    "jobs.smartrecruiters.com",
    "myworkdayjobs.com",
    "pinpointhq.com",
    "breezy.hr",
    "jobvite.com",
)
# Link texts that mean careers, compared lower case with spaces collapsed.
CAREER_PHRASES = {
    "career",
    "careers",
    "jobs",
    "join us",
    "join the team",
    "join our team",
    "we're hiring",
    "we’re hiring",
    "we are hiring",
    "work with us",
    "open roles",
    "open positions",
}
# Ranks, lower is better.
ATS, NAMED, TEXT = 0, 1, 2


def link_text(inner: str) -> str:
    text = html.unescape(TAG_RE.sub(" ", inner))
    return " ".join(text.split()).lower()


def absolute(href: str, page_url: str) -> str | None:
    # The link as an absolute http(s) URL without its fragment, or None.
    url = urljoin(page_url, html.unescape(href.strip()))
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return urlunsplit(parts._replace(fragment=""))


def own_site(url: str, site: str) -> bool:
    # The company's domain, or the same name on another suffix, as when
    # acme.com links its careers page on acme.co.uk.
    domain = domain_from_url(url)
    return domain is not None and domain.split(".")[0] == site.split(".")[0]


def other_ats(host: str) -> bool:
    return any(host == h or host.endswith(f".{h}") for h in OTHER_ATS_HOSTS)


def rank(url: str, text: str, site: str) -> int | None:
    if detect_from_url(url):
        return ATS
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    if other_ats(host):
        return NAMED
    if not own_site(url, site):
        return None
    segments = [s.lower() for s in parts.path.split("/") if s]
    if host.startswith(CAREER_HOSTS) or CAREER_WORDS & set(segments):
        return NAMED
    if text in CAREER_PHRASES:
        return TEXT
    return None


def careers_link(page: str, page_url: str) -> str | None:
    # The best careers link in the page, or None. Ties go to the shortest
    # path (a careers index over one job), then to page order.
    site = domain_from_url(page_url)
    if site is None:
        return None
    best: tuple[int, int, int, str] | None = None
    for order, (href, inner) in enumerate(ANCHOR_RE.findall(page)):
        url = absolute(href[1:-1], page_url)
        if url is None:
            continue
        found = rank(url, link_text(inner), site)
        if found is None:
            continue
        depth = len([s for s in urlsplit(url).path.split("/") if s])
        candidate = (found, depth, order, url)
        if best is None or candidate < best:
            best = candidate
    return best[3] if best else None
