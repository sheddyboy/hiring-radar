from datetime import UTC, datetime

import pytest

from app.features.vacancies.sources.common import (
    check_board,
    from_epoch_ms,
    html_to_extract,
    job,
    workplace_model,
)


def test_html_to_extract_handles_escaped_html() -> None:
    raw = (
        "&lt;p&gt;Join &lt;strong&gt;us&lt;/strong&gt;, now&lt;/p&gt;"
        "&lt;script&gt;x()&lt;/script&gt;"
    )
    assert html_to_extract(raw) == "Join us, now"


def test_html_to_extract_caps_length_and_handles_empty() -> None:
    assert len(html_to_extract("<p>" + "a " * 1000 + "</p>")) == 500
    assert html_to_extract(None) is None
    assert html_to_extract("<div></div>") is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("OnSite", "onsite"),
        ("on-site", "onsite"),
        ("Hybrid", "hybrid"),
        ("remote", "remote"),
        ("unspecified", None),
        (None, None),
    ],
)
def test_workplace_model(raw: str | None, expected: str | None) -> None:
    assert workplace_model(raw) == expected


def test_check_board_rejects_paths() -> None:
    assert check_board("acme-co") == "acme-co"
    for bad in ("../admin", "a/b", "", "a b"):
        with pytest.raises(ValueError):
            check_board(bad)


def test_job_cleans_fields() -> None:
    result = job(
        source="x",
        source_job_id="1",
        url="https://x",
        title="  Head of  Data ",
        location="  ",
        posted_at=datetime(2026, 1, 1),
    )
    assert result["title"] == "Head of Data"
    assert result["location"] is None
    assert result["posted_at"].tzinfo == UTC


def test_from_epoch_ms() -> None:
    assert from_epoch_ms(1750119374985) == datetime(
        2025, 6, 17, 0, 16, 14, 985000, tzinfo=UTC
    )
    assert from_epoch_ms(None) is None
