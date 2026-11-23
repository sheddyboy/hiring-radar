import pytest
from pydantic import ValidationError

from app.features.exclusions.schemas import ExclusionBulkCreate, ExclusionCreate


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("acme.com", "acme.com"),
        ("  ACME.co.uk ", "acme.co.uk"),
        ("https://www.Acme.co.uk/about?x=1", "acme.co.uk"),
        ("http://acme.com:8080", "acme.com"),
        ("www.acme.com.", "acme.com"),
        ("careers.acme.com#jobs", "acme.com"),
    ],
)
def test_domain_is_normalised(raw: str, expected: str) -> None:
    assert ExclusionCreate(kind="domain", value=raw).value == expected


@pytest.mark.parametrize("raw", ["acme", "acme com", "https://", "a_b.com", "   "])
def test_invalid_domain_is_rejected(raw: str) -> None:
    with pytest.raises(ValidationError):
        ExclusionCreate(kind="domain", value=raw)


def test_company_name_is_trimmed_and_keeps_case() -> None:
    item = ExclusionCreate(kind="company", value="  Acme   Holdings  Ltd ")
    assert item.value == "Acme Holdings Ltd"


def test_blank_company_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExclusionCreate(kind="company", value="   ")


def test_unknown_kind_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExclusionCreate(kind="person", value="Jane")


def test_category_defaults_to_client() -> None:
    assert ExclusionCreate(kind="company", value="Acme").category == "client"


def test_unknown_category_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExclusionCreate(kind="company", value="Acme", category="friend")


@pytest.mark.parametrize("count", [0, 1001])
def test_bulk_size_limits(count: int) -> None:
    items = [{"kind": "company", "value": f"Co {i}"} for i in range(count)]
    with pytest.raises(ValidationError):
        ExclusionBulkCreate(items=items)
