from app.features.companies.contact_text import strip_contact_details
from app.features.companies.discovery.save import company_values

# Site text shaped like the 25 Nov finding (a contact sentence in the summary),
# with a fictional company and address.
SITE = (
    "Our tech creates local energy markets to connect buyers and sellers. "
    "And our AI-driven tech keeps things running smoothly. "
    "For media enquiries contact: press.team@gridspring.example"
)


def test_sentences_with_an_email_or_phone_are_dropped() -> None:
    assert strip_contact_details(SITE) == (
        "Our tech creates local energy markets to connect buyers and sellers. "
        "And our AI-driven tech keeps things running smoothly."
    )
    text = "We are hiring. Call us on +44 (0)20 7946 0958 today. Based in Leeds."
    assert strip_contact_details(text) == "We are hiring. Based in Leeds."


def test_text_without_contact_details_is_unchanged() -> None:
    # Money, dates, years and an 8-digit company number are not phone numbers.
    text = (
        "Raised £28m in 2024-2025. Company number 13741813. "
        "Visit acme.com for more.  Two spaces stay."
    )
    assert strip_contact_details(text) == text


def test_discovery_saves_the_summary_without_contact_details() -> None:
    candidate = {
        "name": "Gridspring",
        "domain": "gridspring.example",
        "site": {"home": {"url": "https://gridspring.example/"}},
        "description": SITE,
        "facts": {},
        "flags": [],
    }
    values = company_values(candidate)
    assert values is not None
    assert "@" not in values["summary"]
    assert values["summary"].startswith("Our tech creates")
