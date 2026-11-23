import pytest

from app.integrations.exa.shapes import Evaluation, WebsetItem
from tests.conftest import load_fixture


@pytest.mark.parametrize(
    ("raw", "verdict"),
    [
        ("yes", "yes"),
        (True, "yes"),
        ("true", "yes"),
        ("no", "no"),
        (False, "no"),
        ("unclear", "unclear"),
        (None, "unclear"),
    ],
)
def test_verdicts_accept_both_spellings(raw, verdict) -> None:
    assert Evaluation(criterion="c", satisfied=raw).satisfied == verdict


def test_references_without_urls_are_dropped() -> None:
    evaluation = Evaluation(
        criterion="c", references=[{"url": "https://a.com"}, {"title": "no url"}]
    )
    assert [r.url for r in evaluation.references] == ["https://a.com"]


def test_fixture_items_parse() -> None:
    raw = load_fixture("exa_items_page1.json")["data"]
    raw += load_fixture("exa_items_page2.json")["data"]
    items = [WebsetItem.model_validate(i) for i in raw]

    assert len(items) == 12
    first = items[0]
    assert first.properties["company"]["name"] == "Qureight"
    assert {e.satisfied for e in first.evaluations} == {"yes"}
    assert first.enrichments[0].enrichment_id.startswith("wenrich_")
    oakhurst = next(i for i in items if i.id == "witem_test_oakhurst")
    assert "unclear" in {e.satisfied for e in oakhurst.evaluations}


def test_enrichments_still_running_are_empty() -> None:
    item = WebsetItem.model_validate({"id": "witem_1", "enrichments": None})
    assert item.enrichments == []
