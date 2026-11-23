import pytest

from app.features.vacancies.matching import (
    LEVELS,
    allowed_levels,
    rule_reason,
    seniority,
)


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Chief Financial Officer", "executive"),
        ("CFO, UK", "executive"),
        ("Managing Director, Payments", "executive"),
        ("Senior Vice President, Sales", "vp"),
        ("VP Engineering", "vp"),
        ("Head of Data", "director"),
        ("Finance Director", "director"),
        ("Senior Backend Engineer", "senior"),
        ("Engineering Lead", "senior"),
        ("Graduate Analyst", "junior"),
        ("Summer Internship 2027", "junior"),
        ("Software Engineer", "mid"),
        ("Account Executive", "mid"),
        ("Strategy and Operations Lead, CEO Office", "senior"),
        ("Principal, CEO Office", "senior"),
    ],
)
def test_seniority_from_title(title: str, level: str) -> None:
    assert seniority(title) == level


@pytest.mark.parametrize(
    ("levels", "allowed"),
    [
        ([], {"mid", "senior", "director", "vp", "executive"}),
        (["Director"], {"director", "vp", "executive"}),
        (["C-suite"], {"executive"}),
        (["Head of", "C-level"], {"director", "vp", "executive"}),
        (["Something unknown"], {"mid", "senior", "director", "vp", "executive"}),
    ],
)
def test_allowed_levels_are_lowest_named_and_above(
    levels: list[str], allowed: set[str]
) -> None:
    assert allowed_levels({"seniority_levels": levels}) == allowed


def vacancy(**values: object) -> dict:
    return {
        "title": "CFO",
        "seniority": "executive",
        "status": "verified_live",
        "is_agency_ad": False,
        **values,
    }


def passes(role: dict, allowed: set[str], criteria: dict | None = None) -> bool:
    return rule_reason(role, allowed, criteria or {}) is None


def test_rule_reason() -> None:
    allowed = {"director", "vp", "executive"}
    assert passes(vacancy(), allowed)
    assert rule_reason(vacancy(status="closed"), allowed, {}) == "Not live"
    assert rule_reason(vacancy(is_agency_ad=True), allowed, {}) == "Agency advert"
    assert not passes(vacancy(title="Analyst", seniority="mid"), allowed)
    # Rows stored before seniority existed fall back to the title.
    assert passes(vacancy(seniority=None, title="Head of Finance"), allowed)


def test_manual_possibly_live_roles_skip_llm_scoring() -> None:
    role = {"status": "possibly_live", "is_agency_ad": False, "seniority": "executive"}
    assert not passes(role, set(LEVELS))


def test_excluded_role_keywords_match_whole_words() -> None:
    criteria = {"exclude_role_keywords": ["Sales", "customer success"]}
    allowed = set(LEVELS)
    assert rule_reason(vacancy(title="Head of Sales"), allowed, criteria) == (
        'Title matches excluded "Sales"'
    )
    assert not passes(vacancy(title="VP Customer Success, EMEA"), allowed, criteria)
    assert passes(vacancy(title="Salesforce Admin Director"), allowed, criteria)
    assert passes(
        vacancy(title="Head of Sales"), allowed, {"exclude_role_keywords": [" "]}
    )


def test_workplace_models_filter_known_models_only() -> None:
    criteria = {"workplace_models": ["remote", "hybrid"]}
    allowed = set(LEVELS)
    assert passes(vacancy(workplace_model="remote"), allowed, criteria)
    assert not passes(vacancy(workplace_model="onsite"), allowed, criteria)
    # Unknown models are left to the LLM.
    assert passes(vacancy(workplace_model=None), allowed, criteria)
    assert passes(vacancy(workplace_model="onsite"), allowed, {"workplace_models": []})


def test_target_roles_skip_the_seniority_rule() -> None:
    allowed = {"senior", "director", "vp", "executive"}
    criteria = {"target_roles": ["Engineering Manager", "CFO"]}
    manager = vacancy(title="Engineering Manager, Payments", seniority="mid")
    assert passes(manager, allowed, criteria)
    mobile = vacancy(title="Mobile Engineering Manager", seniority="mid")
    assert passes(mobile, allowed, criteria)
    # Other mid titles are still below the project's levels.
    account = vacancy(title="Account Manager", seniority="mid")
    assert not passes(account, allowed, criteria)
    # Without target roles nothing changes.
    assert not passes(manager, allowed, {})


def test_excluded_words_beat_target_roles() -> None:
    criteria = {
        "target_roles": ["Engineering Manager"],
        "exclude_role_keywords": ["Intern"],
    }
    role = vacancy(title="Engineering Manager Intern", seniority="junior")
    assert rule_reason(role, {"senior"}, criteria) == 'Title matches excluded "Intern"'


def test_target_roles_do_not_pass_roles_that_are_not_live() -> None:
    criteria = {"target_roles": ["Engineering Manager"]}
    role = vacancy(title="Engineering Manager", seniority="mid", status="closed")
    assert rule_reason(role, {"senior"}, criteria) == "Not live"


def test_search_roles_are_scored_unconfirmed_but_never_closed_ones() -> None:
    allowed = {"director", "vp", "executive"}
    for status in ("possibly_live", "unverified"):
        assert passes(vacancy(source="search", status=status), allowed)
    assert rule_reason(vacancy(source="search", status="closed"), allowed, {}) == (
        "Not live"
    )
    # Only search roles: a careers page or manual role must be verified.
    assert rule_reason(vacancy(source="manual", status="possibly_live"), allowed, {})
    agency = vacancy(source="search", status="unverified", is_agency_ad=True)
    assert rule_reason(agency, allowed, {}) == "Agency advert"
