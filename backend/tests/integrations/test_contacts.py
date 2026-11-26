import json
import logging

import pytest

from app.integrations import contacts
from app.integrations.contacts import fake
from app.integrations.contacts.titles import holds_role

PEOPLE = [
    {
        "name": "Wren Abernathy",
        "title": "Chief Financial Officer",
        "email": "wren@acme.example",
    },
    {
        "name": "Odile Marchetti",
        "title": "Co-founder & Chief Executive Officer",
        "email": "odile@acme.example",
    },
    {
        "name": "Bram Ostrowski",
        "title": "Chair of the Board",
        "email": "bram@acme.example",
    },
]


@pytest.mark.parametrize(
    ("title", "role"),
    [
        ("Chief Executive Officer", "CEO"),
        ("Co-founder & Chief Executive Officer", "Founder and CEO"),
        ("CEO", "Chief Executive"),
        ("Chairman", "Chair of the board"),
        ("Head of Finance and Operations", "Head of Finance"),
        ("VP of Engineering", "VP Engineering"),
    ],
)
def test_titles_that_hold_the_role(title: str, role: str) -> None:
    assert holds_role(title, role)


@pytest.mark.parametrize(
    ("title", "role"),
    [
        ("Chief Financial Officer", "CEO"),
        ("Finance Manager", "Head of Finance"),
        ("Chief Technology Officer", "Chief Executive Officer"),
        ("CEO", ""),
    ],
)
def test_titles_that_do_not(title: str, role: str) -> None:
    assert not holds_role(title, role)


@pytest.fixture
def acme(monkeypatch: pytest.MonkeyPatch) -> None:
    def load_people(domain: str):
        return ("acme", PEOPLE) if domain == "acme.example" else ("", [])

    monkeypatch.setattr(fake, "load_people", load_people)


@pytest.mark.parametrize(
    "domain", ["acme.com", "acme.example.com", "example", "acme.co.uk"]
)
async def test_fake_refuses_real_domains(domain: str) -> None:
    with pytest.raises(ValueError, match=".example"):
        await fake.find_people(domain, ["CEO"])


@pytest.mark.usefixtures("acme")
async def test_fake_orders_by_role_and_never_repeats() -> None:
    found = await fake.find_people(
        "acme.example", ["Chair", "CEO", "Chair of the board"]
    )
    assert [p["full_name"] for p in found] == ["Bram Ostrowski", "Odile Marchetti"]
    assert found[0]["provider_ref"] == "fake:acme:2"
    assert await fake.find_people("acme.example", ["CTO"]) == []
    assert await fake.find_people("other.example", ["CEO"]) == []


async def test_registry_drops_unusable_people_and_traces_no_names(
    monkeypatch: pytest.MonkeyPatch, spans, caplog
) -> None:
    async def provider(domain: str, roles: list[str]):
        return [
            {
                "full_name": "Odile Marchetti",
                "job_title": "CEO",
                "email": "odile@acme.example",
                "provider_ref": "r1",
            },
            {
                "full_name": "Off Domain",
                "job_title": "CFO",
                "email": "x@elsewhere.example",
                "provider_ref": "r2",
            },
            {
                "full_name": "",
                "job_title": "COO",
                "email": "y@acme.example",
                "provider_ref": "r3",
            },
            {
                "full_name": "Sub Domain",
                "job_title": "Chair",
                "email": "s@uk.acme.example",
                "provider_ref": "r4",
            },
        ]

    monkeypatch.setitem(contacts.PROVIDERS, "fake", provider)
    with caplog.at_level(logging.DEBUG):
        people = await contacts.find_people("acme.example", ["CEO"])
    assert [p["provider_ref"] for p in people] == ["r1", "r4"]
    [span] = spans.get_finished_spans()
    assert span.name == "contacts.lookup"
    traced = json.dumps({**dict(span.attributes)})
    for secret in ("Odile", "Marchetti", "odile@", "Sub Domain", "s@uk"):
        assert secret not in traced
        assert secret not in caplog.text
    assert '"titles": ["CEO", "Chair"]' in span.attributes["output.value"]
    assert "2 unusable" in caplog.text
