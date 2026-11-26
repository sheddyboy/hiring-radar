"""Relevance scoring for one project's vacancies, run at the end of a refresh.
Roles that pass the rules and are new or changed since their last score (or
scored before the project's criteria changed, or whose company has news signals
found since) go to the LLM, with the company's recent signals, in batches, a few
batches at a time; every scored role is stored, so reruns never rescore it. A
role the rules rule out is stored at 0 with the rule as its reason, whether or
not it was scored before."""

import asyncio
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.schemas import MAX_EXTRACT
from app.features.signals import queries as signal_queries
from app.features.vacancies import prompts, queries
from app.features.vacancies.corrections import apply_corrections
from app.features.vacancies.matching import allowed_levels, rule_reason
from app.features.vacancies.prompts import RoleScore, RoleScoreList
from app.features.vacancies.schemas import DIMENSIONS, FILTER_REASON
from app.integrations.llm import call_llm
from app.streaming import emit_event

logger = logging.getLogger(__name__)

SCORE_BATCH = 15
MAX_REASONS = 3


def clamp(score: int) -> int:
    return max(0, min(100, score))


def dimension_rows(score: RoleScore) -> list[dict[str, Any]] | None:
    # None when any part lacks a reason, so the whole role is retried.
    rows = []
    for name in DIMENSIONS:
        part = getattr(score, name)
        if not part.reason.strip():
            return None
        rows.append(
            {
                "dimension": name,
                "score": clamp(part.score),
                "reason": part.reason.strip(),
            }
        )
    return rows


def score_row(vacancy: dict[str, Any], score: RoleScore | None) -> dict | None:
    # None when the reply gave no usable reasons for the score or any of its
    # parts: the role is retried next run.
    reasons = [r.strip() for r in score.reasons if r.strip()] if score else []
    dimensions = dimension_rows(score) if reasons else None
    if not dimensions:
        return None
    return {
        "vacancy_id": vacancy["id"],
        "relevance_score": clamp(score.score),
        "score_dimensions": dimensions,
        # The role's own page is the evidence for every reason.
        "score_reasons": [
            {"reason": reason, "evidence_url": vacancy["url"]}
            for reason in reasons[:MAX_REASONS]
        ],
    }


def filtered_row(vacancy: dict[str, Any], rule: str) -> dict[str, Any]:
    # Score 0 hides the role from default views and keeps its review status.
    # Parts are filled, not empty, so the query does not treat it as unscored.
    reason = f"{FILTER_REASON}: {rule}"
    return {
        "vacancy_id": vacancy["id"],
        "relevance_score": 0,
        "score_dimensions": [
            {"dimension": name, "score": 0, "reason": reason} for name in DIMENSIONS
        ],
        "score_reasons": [{"reason": reason, "evidence_url": vacancy["url"]}],
    }


def advert_evidence(vacancy: dict[str, Any]) -> dict[str, Any]:
    # A relevant live role is a hiring signal on the company.
    head = ", ".join(v for v in (vacancy["title"], vacancy["location"]) if v)
    extract = f"{head}. {vacancy['description_extract'] or ''}".strip()
    return {
        "vacancy_id": vacancy["id"],
        "source_url": vacancy["url"],
        # A search role's advert is a search result, not the company's feed.
        "source_type": "search" if vacancy.get("source") == "search" else "ats",
        "extract": extract[:MAX_EXTRACT],
        "published_at": vacancy["posted_at"],
    }


async def save_scores(
    conn: AsyncConnection,
    run: dict[str, Any],
    project: dict[str, Any],
    batch: list[dict[str, Any]],
    rows: list[dict[str, Any]],
) -> None:
    # Saved under the scored project, which a company's own refresh run can
    # score besides its own.
    org_id = run["org_id"]
    await queries.upsert_project_vacancies(conn, org_id, project["id"], rows)
    min_score = get_settings().vacancy_min_relevance_score
    relevant = {r["vacancy_id"] for r in rows if r["relevance_score"] >= min_score}
    by_company: dict[Any, list[dict]] = {}
    for vacancy in batch:
        if vacancy["id"] in relevant:
            by_company.setdefault(vacancy["company_id"], []).append(
                advert_evidence(vacancy)
            )
    for company_id, items in by_company.items():
        await company_queries.add_evidence(conn, org_id, company_id, items)


async def score_batch(
    criteria: dict[str, Any], batch: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    # One LLM call for up to SCORE_BATCH roles: the rows it scored and usage.
    # No database work, so several can run at once.
    keyed = [(f"R{n}", vacancy) for n, vacancy in enumerate(batch, 1)]
    messages = prompts.score_relevance(criteria, keyed)
    result, usage = await call_llm("score_relevance", "smart", RoleScoreList, messages)
    by_key = {s.role.strip().upper(): s for s in result.scores} if result else {}
    rows = [row for key, v in keyed if (row := score_row(v, by_key.get(key)))]
    return rows, usage


async def score_project(
    conn: AsyncConnection, run: dict[str, Any], project: dict[str, Any]
) -> dict[str, int]:
    criteria = project["criteria"]
    allowed = allowed_levels(criteria)
    # Scored as consultants see them, so corrected titles and levels count.
    candidates = [
        apply_corrections(row)
        for row in await queries.list_scoring_candidates(
            conn, run["org_id"], project["id"]
        )
    ]
    passing, filtered = [], []
    for vacancy in candidates:
        rule = rule_reason(vacancy, allowed, criteria)
        if rule is None:
            passing.append(vacancy)
        else:
            # Stored at 0 so it shows with low scores, and is not a candidate
            # again until it or the criteria change.
            filtered.append(filtered_row(vacancy, rule))
    await queries.upsert_project_vacancies(conn, run["org_id"], project["id"], filtered)
    # Recent company news goes with each role, for its agency demand and value.
    signals = await signal_queries.recent_signals(
        conn, run["org_id"], [v["company_id"] for v in passing]
    )
    for vacancy in passing:
        vacancy["signals"] = signals.get(vacancy["company_id"], [])
    counts = {
        "rule_filtered": len(candidates) - len(passing),
        "scored": 0,
        "unscored": 0,
        "llm_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }
    settings = get_settings()
    batches = [
        passing[start : start + SCORE_BATCH]
        for start in range(0, len(passing), SCORE_BATCH)
    ]
    budget = settings.refresh_max_llm_calls
    # Out of budget: these wait for the next run, which picks them up.
    counts["unscored"] += sum(len(batch) for batch in batches[budget:])
    wave = max(1, settings.refresh_score_concurrency)
    for start in range(0, min(budget, len(batches)), wave):
        group = batches[start : min(start + wave, budget)]
        results = await asyncio.gather(
            *(score_batch(criteria, batch) for batch in group),
            return_exceptions=True,
        )
        # Saved one batch at a time: one connection runs one query at a time.
        for batch, result in zip(group, results, strict=True):
            if isinstance(result, BaseException):
                # One failed call leaves only its batch for the next run.
                logger.warning("Scoring a batch failed: %s", type(result).__name__)
                counts["llm_calls"] += 1
                counts["unscored"] += len(batch)
                continue
            rows, usage = result
            for key, value in usage.items():
                counts[key] += value
            counts["scored"] += len(rows)
            counts["unscored"] += len(batch) - len(rows)
            await save_scores(conn, run, project, batch, rows)
    await emit_event(
        conn,
        run["org_id"],
        run["id"],
        "progress",
        f"Scored {counts['scored']} roles, {counts['unscored']} left for later",
        {key: counts[key] for key in ("rule_filtered", "scored", "unscored")},
    )
    return counts
