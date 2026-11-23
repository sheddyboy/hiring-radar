import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.features.vacancies.sources import careers_page
from tests.conftest import FIXTURES

PAGE_URL = "https://acme.com/careers"


def page(name: str) -> str:
    return Path(FIXTURES / name).read_text()


def test_reads_postings_from_item_list_and_graph() -> None:
    jobs = careers_page.parse_job_postings(
        page("careers_jsonld.html"), PAGE_URL, "acme.com"
    )
    assert [j["title"] for j in jobs] == ["Chief Financial Officer", "VP Engineering"]
    cfo, vp = jobs
    assert cfo == {
        "source": "careers_page",
        "source_job_id": "CFO-1",
        "url": "https://acme.com/careers/cfo",
        "title": "Chief Financial Officer",
        "location": "London, GB",
        "workplace_model": None,
        "employment_type": "Full-time",
        "posted_at": datetime(2026, 10, 1, tzinfo=UTC),
        "closes_at": datetime(2099, 12, 31, tzinfo=UTC),
        "description_extract": "Lead finance at Acme.",
    }
    # No identifier, so the posting URL is the job id.
    assert vp["source_job_id"] == "https://careers.acme.com/jobs/vp-eng"
    assert vp["workplace_model"] == "remote"
    assert vp["employment_type"] == "Full-time, contractor"
    assert vp["posted_at"] == datetime(2026, 10, 3, 9, tzinfo=UTC)
    assert vp["closes_at"] is None


def test_testimonials_are_never_roles() -> None:
    # Job titles in page text are not job postings.
    found = careers_page.parse_job_postings(
        page("careers_testimonials.html"),
        "https://token.io/careers",
        "token.io",
    )
    assert found == []


@pytest.mark.parametrize(
    "block",
    [
        "{not json",
        '{"@type": "JobPosting", "title": "CFO", "url": "https://other.com/cfo"}',
        '{"@type": "JobPosting", "url": "https://acme.com/cfo"}',
        '{"@type": "JobPosting", "title": "CFO"}',
        '{"@type": "JobPosting", "title": "CFO", "url": "https://acme.com/cfo",'
        ' "validThrough": "2001-01-01"}',
        '[{"@type": "Organization"}, 3, "text"]',
    ],
)
def test_skips_unusable_postings(block: str) -> None:
    html = f'<script type="application/ld+json">{block}</script>'
    assert careers_page.parse_job_postings(html, PAGE_URL, "acme.com") == []


async def test_fetch_uses_final_url(mock_http) -> None:
    body = page("careers_jsonld.html")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "acme.com":
            return httpx.Response(
                302, headers={"Location": "https://careers.acme.com/en/"}
            )
        return httpx.Response(200, text=body)

    mock_http(handler)
    jobs = await careers_page.fetch_jobs(PAGE_URL, "acme.com")
    assert jobs[0]["url"] == "https://careers.acme.com/careers/cfo"


async def test_fetch_span_counts_json_ld_blocks(mock_http, spans) -> None:
    mock_http(lambda req: httpx.Response(200, text="<p>No postings</p>"))
    assert await careers_page.fetch_jobs(PAGE_URL, "acme.com") == []
    (span,) = spans.get_finished_spans()
    assert json.loads(span.attributes["output.value"]) == {
        "count": 0,
        "final_url": PAGE_URL,
        "json_ld_blocks": 0,
    }


async def test_fetch_raises_on_failure(mock_http) -> None:
    mock_http(lambda req: httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        await careers_page.fetch_jobs(PAGE_URL, "acme.com")
