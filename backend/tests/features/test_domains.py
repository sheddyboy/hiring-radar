import pytest

from app.features.companies.domains import canonical_domain, domain_from_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("acme.com", "acme.com"),
        ("https://www.Acme.co.uk:443/about?x=1", "acme.co.uk"),
        ("careers.acme.co.uk", "acme.co.uk"),
        ("http://jobs.acme.com/#open", "acme.com"),
        ("acme.com.au", "acme.com.au"),
        ("ACME.COM.", "acme.com"),
        ("https://user@acme.io", "acme.io"),
        # Private suffixes keep hosted apps apart instead of merging into the host.
        ("acme.github.io", "acme.github.io"),
    ],
)
def test_canonical_domain(raw: str, expected: str) -> None:
    assert canonical_domain(raw) == expected


@pytest.mark.parametrize(
    "raw", ["acme", "co.uk", "192.168.0.1", "https://", "a_b.com", "acme com", ""]
)
def test_invalid_domain_raises(raw: str) -> None:
    with pytest.raises(ValueError):
        canonical_domain(raw)


def test_domain_from_url_is_safe() -> None:
    assert domain_from_url("https://news.acme.co.uk/story") == "acme.co.uk"
    assert domain_from_url("not a url") is None


def test_reserved_example_domains_are_kept() -> None:
    # The demo's fictional companies (slice 27c) live on .example.
    assert canonical_domain("https://careers.brightvault.example/jobs") == (
        "brightvault.example"
    )
    assert domain_from_url("https://www.kestrelledger.example/") == (
        "kestrelledger.example"
    )
