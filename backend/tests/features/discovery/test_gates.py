from datetime import date

from app.features.companies.discovery import gates
from app.features.companies.discovery.items import keyword_text
from tests.features.discovery.exa_items import PROJECT, candidates

TODAY = date(2026, 11, 21)


def checked(name: str, criteria: dict | None = None) -> list[dict]:
    candidate = candidates()[name]
    kept, _ = gates.keep_sourced(candidate["facts"])
    return gates.conflict_flags(
        {**candidate, "facts": kept}, criteria or PROJECT, TODAY, 3
    )


def codes(name: str, criteria: dict | None = None) -> set[str]:
    return {f["code"] for f in checked(name, criteria)}


def test_keyword_hit_matches_whole_words_only() -> None:
    assert gates.keyword_hit("An online pharmacy platform", ["pharma"]) is None
    assert gates.keyword_hit("A pharma company", ["pharma"]) == "pharma"
    assert gates.keyword_hit("Drug discovery for rare disease", ["drug discovery"])
    assert gates.keyword_hit("Crypto-native payments", ["crypto"]) == "crypto"
    assert gates.keyword_hit("Cryptography tools", ["crypto"]) is None
    assert gates.keyword_hit("anything", ["", "  "]) is None


def test_online_pharmacy_is_not_excluded_as_pharma() -> None:
    # The spike's Evaro case: a pharmacy platform excluded by "pharma".
    evaro = candidates()["Evaro"]
    text = f"{keyword_text(evaro)} An online pharmacy platform."
    assert gates.keyword_hit(text, PROJECT["exclude_keywords"]) is None


def test_clean_company_has_no_flags() -> None:
    assert checked("Numan") == []


def test_private_equity_stage_conflicts_with_a_passed_funding_check() -> None:
    (found,) = [f for f in checked("Hexarad") if f["code"] == "funding_stage_conflict"]
    assert found["values"]["funding_stage"] == "Private equity backed"
    assert found["values"]["exa_check"]
    assert found["source_urls"]


def test_facts_citing_only_linkedin_are_dropped() -> None:
    # Lilli: Exa's wrong "Public" stage and its headcount cite only LinkedIn,
    # so neither is kept, and no conflict is raised from them.
    lilli = candidates()["Lilli"]
    kept, dropped = gates.keep_sourced(lilli["facts"])
    assert {"funding_stage", "employees"} <= set(dropped)
    assert "funding_date" in kept
    assert codes("Lilli") == set()


def test_wide_headcount_gap_conflicts() -> None:
    candidate = {
        "verdicts": [],
        "facts": {"employees": {"value": 56, "refs": ["https://a.com"]}},
        "profile": {"hq_country": None, "employees": 15},
    }
    (found,) = gates.conflict_flags(candidate, {}, TODAY, 3)
    assert found["code"] == "size_conflict"


def test_profile_hq_outside_project_locations() -> None:
    (found,) = [f for f in checked("Micrima Limited") if f["code"] == "hq_conflict"]
    assert found["values"]["hq_country"] == "united states"


def test_old_round_conflicts_with_recent_funding_check() -> None:
    (found,) = [
        f for f in checked("Fernbrook Health") if f["code"] == "funding_date_conflict"
    ]
    assert found["values"]["funding_date"] == "2019-02-18"


def test_future_round_and_unclear_verdict() -> None:
    found = codes("Oakhurst Care")
    assert "funding_date_conflict" in found
    assert any(code.startswith("unclear_") for code in found)


def test_blocked_references_leave_no_fact() -> None:
    pellmell = candidates()["Pellmell Clinics"]
    kept, dropped = gates.keep_sourced(pellmell["facts"])
    assert kept == {}
    assert "funding_stage" in dropped


def test_stage_ranges() -> None:
    assert gates.stage_allowed("series b", ["Series A to C"])
    assert not gates.stage_allowed("series d", ["Series A to C"])
    assert gates.stage_allowed("series b", ["Series B", "Series C"])
    assert not gates.stage_allowed("seed", ["Series A-C"])
    assert gates.stage_allowed("series e or later", [])
    assert gates.stage_allowed("unknown", ["Series A"])


def test_off_list_stage_conflicts() -> None:
    criteria = {**PROJECT, "funding_stages": ["Series C"]}
    assert "funding_stage_conflict" in codes("Numan", criteria)


def test_size_range_and_slack() -> None:
    assert gates.size_range(["51-200 employees", "201-500"]) == (51, 500)
    assert gates.size_range(["1000+"]) == (1000, 10**9)
    assert gates.size_range(["large"]) is None
    criteria = {**PROJECT, "company_sizes": ["1000-5000"]}
    assert "size_conflict" in codes("Numan", criteria)


def test_ownership_conflict() -> None:
    candidate = {
        "verdicts": [
            {"checks": "ownership", "satisfied": "yes", "reasoning": "r", "refs": []}
        ],
        "facts": {"ownership": {"value": "Subsidiary or acquired", "refs": ["u"]}},
        "profile": {"hq_country": None, "employees": None},
    }
    flags = gates.conflict_flags(candidate, {"description": "d"}, TODAY, 3)
    assert [f["code"] for f in flags] == ["ownership_conflict"]
    independent = {
        **candidate,
        "verdicts": [],
        "facts": {"ownership": {"value": "Independent", "refs": ["u"]}},
    }
    assert gates.conflict_flags(independent, {"ownership": ["pe_backed"]}, TODAY, 3)
    assert not gates.conflict_flags(independent, {"ownership": ["vc_backed"]}, TODAY, 3)


def test_hq_enrichment_disagreeing_with_profile() -> None:
    candidate = {
        "verdicts": [],
        "facts": {"hq_country": {"value": "Slovenia", "refs": ["https://a.si"]}},
        "profile": {"hq_country": "United Kingdom", "employees": None},
    }
    (found,) = gates.conflict_flags(candidate, {}, TODAY, 3)
    assert found["code"] == "hq_conflict"
    assert found["source_urls"] == ["https://a.si"]


def test_blanked_fields() -> None:
    flags = checked("Hexarad") + checked("Micrima Limited")
    assert gates.blanked_fields(flags) >= {"funding_stage", "hq_location"}


def test_years_before_handles_leap_day() -> None:
    assert gates.years_before(date(2028, 2, 29), 3) == date(2025, 2, 28)
