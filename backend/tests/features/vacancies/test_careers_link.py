import pytest

from app.features.vacancies.sources.careers_link import careers_link
from tests.conftest import FIXTURES

PAGE = "https://www.acme.com/"


def links(*anchors: str) -> str:
    return "<nav>" + "".join(anchors) + "</nav>"


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        # A nav link named careers, relative to the page.
        (links('<a href="/careers">Careers</a>'), "https://www.acme.com/careers"),
        # An ATS board beats the company's own careers page.
        (
            links(
                '<a href="/careers">Careers</a>',
                "<a href='https://jobs.ashbyhq.com/acme'>Open roles</a>",
            ),
            "https://jobs.ashbyhq.com/acme",
        ),
        # A careers subdomain of the company.
        (
            links('<a href="https://careers.acme.com/">Work here</a>'),
            "https://careers.acme.com/",
        ),
        # Only the text says careers.
        (links('<a href="/people">Join <b>us</b></a>'), "https://www.acme.com/people"),
        # Another job site, linked as "Career", as Plum's footer does.
        (
            links(
                '<a href="https://link.acme.com/x">Join now</a>',
                '<a href="https://apply.workable.com/acme/">Career</a>',
            ),
            "https://apply.workable.com/acme/",
        ),
        # A readable ATS board beats another job site.
        (
            links(
                '<a href="https://acme.jobs.personio.de/">Jobs</a>',
                '<a href="https://boards.greenhouse.io/acme">Jobs</a>',
            ),
            "https://boards.greenhouse.io/acme",
        ),
        # A Teamtailor site is a readable board too.
        (
            links(
                '<a href="https://acme.jobs.personio.de/">Jobs</a>',
                '<a href="https://acme.teamtailor.com/jobs">Jobs</a>',
            ),
            "https://acme.teamtailor.com/jobs",
        ),
        # The same name on another suffix is still the company's site.
        (
            links('<a href="https://acme.co.uk/careers">Careers</a>'),
            "https://acme.co.uk/careers",
        ),
        # The careers index beats one job under it; fragments are dropped.
        (
            links(
                '<a href="/careers/senior-engineer">Senior Engineer</a>',
                '<a href="/careers#top">Careers</a>',
            ),
            "https://www.acme.com/careers",
        ),
        # Another site's careers page, mail and script links are ignored.
        (
            links(
                '<a href="https://partner.io/careers">Careers</a>',
                '<a href="mailto:jobs@acme.com">Jobs</a>',
                '<a href="javascript:void(0)">Careers</a>',
            ),
            None,
        ),
        # Nothing about careers at all.
        (
            links('<a href="/about">About</a>', '<a href="/blog/jobs-report">Blog</a>'),
            None,
        ),
    ],
)
def test_careers_link(page: str, expected: str | None) -> None:
    assert careers_link(page, PAGE) == expected


def test_careers_link_in_a_real_homepage() -> None:
    home = (FIXTURES / "site_home.html").read_text()
    found = careers_link(home, "https://northwindpay.com/")
    assert found == "https://www.northwindpay.co.uk/careers"
