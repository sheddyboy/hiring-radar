from uuid import uuid4

from app.features.candidates import ranking


def cand(
    headline: str, title: str, level: str, sectors: list[str], status: str = "active"
) -> dict:
    return {
        "id": uuid4(),
        "headline": headline,
        "current_title": title,
        "seniority": level,
        "sectors": sectors,
        "achievements": [],
        "status": status,
    }


CFO = {
    "vacancy_title": "Chief Financial Officer",
    "vacancy_seniority": "executive",
    "company_sector": "Payments",
}


def test_sector_level_and_title_all_count() -> None:
    target = ranking.target_of(CFO, ["Fintech"])
    fintech_cfo = cand(
        "CFO who took a lender to Series C", "CFO", "executive", ["Fintech"]
    )
    health_cto = cand(
        "CTO for a diagnostics scale-up", "CTO", "executive", ["Healthtech"]
    )
    junior_fin = cand("Finance manager", "Finance Manager", "mid", ["Payments"])
    assert ranking.score(fintech_cfo, target) > ranking.score(junior_fin, target)
    assert ranking.score(fintech_cfo, target) > ranking.score(health_cto, target)
    # "CFO" in the title meets "Chief Financial Officer" in the role.
    assert (
        ranking.score(fintech_cfo, target)
        - ranking.score(cand("x", "Operator", "executive", ["Fintech"]), target)
        == 2
    )


def test_one_level_below_still_counts_a_little() -> None:
    target = ranking.target_of(CFO, [])
    vp = cand("x", "x", "vp", [])
    mid = cand("x", "x", "mid", [])
    assert ranking.score(vp, target) == 1 and ranking.score(mid, target) == 0


def test_news_lead_is_a_director_level_hire() -> None:
    target = ranking.target_of({"vacancy_title": None, "company_sector": "Energy"}, [])
    assert target["level"] == ranking.level("director")
    assert target["title_words"] == set()


def test_shortlist_skips_archived_and_caps() -> None:
    target = ranking.target_of(CFO, ["Fintech"])
    pool = [cand(f"c{n}", "CFO", "executive", ["Fintech"]) for n in range(12)]
    pool.append(
        cand("archived", "CFO", "executive", ["Fintech", "Payments"], status="archived")
    )
    short = ranking.shortlist(pool, target)
    assert len(short) == ranking.SHORTLIST
    assert all(c["status"] == "active" for c in short)
    assert [c["headline"] for c in short[:2]] == ["c0", "c1"]
