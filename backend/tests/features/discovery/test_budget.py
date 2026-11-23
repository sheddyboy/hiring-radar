from app.config import get_settings
from app.features.companies.discovery.budget import (
    discovery_count,
    estimate_cost,
    spend_cap,
)
from app.features.companies.discovery.exa_search import exclude_rows, rows_hash


def test_target_within_every_cap() -> None:
    assert discovery_count(30, 0, 15.0, get_settings()) == (30, None)


def test_count_caps_in_order() -> None:
    settings = get_settings()
    # $3 at $0.07 a company is 42, under the max of 50.
    assert discovery_count(100, 0, 15.0, settings) == (42, "run_budget")
    generous = settings.model_copy(update={"exa_run_budget_dollars": 10.0})
    assert discovery_count(100, 0, 15.0, generous) == (50, "max_count")
    run_capped = settings.model_copy(update={"exa_run_budget_dollars": 1.0})
    assert discovery_count(30, 0, 15.0, run_capped) == (14, "run_budget")
    assert discovery_count(30, 14.0, 15.0, settings) == (14, "monthly_budget")
    assert discovery_count(30, 15.0, 15.0, settings) == (0, "monthly_budget")
    assert discovery_count(30, 20.0, 15.0, settings) == (0, "monthly_budget")


def test_exclude_rows_merge_domain_exclusions_and_project_companies() -> None:
    rows = exclude_rows(
        [
            {"kind": "domain", "value": "client.com"},
            {"kind": "company", "value": "Some Name"},
        ],
        [
            {"name": "Acme", "domain": "acme.com"},
            {"name": "Client", "domain": "client.com"},
        ],
    )
    assert rows == [
        {"name": "Acme", "url": "https://acme.com"},
        {"name": "Client", "url": "https://client.com"},
    ]
    assert rows_hash(rows) == rows_hash(list(rows))
    assert rows_hash(rows) != rows_hash(rows[:1])


def test_estimate_cost_from_progress() -> None:
    settings = get_settings()
    # The 26b fintech rerun: 519 analysed, 25 found, Exa reported $1.76.
    assert round(estimate_cost({"analyzed": 519, "found": 25}, settings), 2) == 1.85
    assert estimate_cost({}, settings) == 0


def test_spend_cap_is_the_run_budget_or_the_month_left() -> None:
    settings = get_settings()
    assert spend_cap(0, 15.0, settings) == (3.0, "run_budget")
    assert spend_cap(13.5, 15.0, settings) == (1.5, "monthly_budget")
    assert spend_cap(20, 15.0, settings) == (0.0, "monthly_budget")


def test_caps_use_the_org_monthly_cap() -> None:
    # An admin's $5 cap, not the $15 default, bounds the count and the live stop.
    settings = get_settings()
    assert discovery_count(30, 4.0, 5.0, settings) == (14, "monthly_budget")
    assert discovery_count(30, 5.0, 5.0, settings) == (0, "monthly_budget")
    assert spend_cap(4.0, 5.0, settings) == (1.0, "monthly_budget")
    assert spend_cap(0, 50.0, settings) == (3.0, "run_budget")
