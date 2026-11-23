"""The 'signals' run handler: read recent news about a project's monitored
companies and store the hiring signals in it, each with its article.

payload {"company_ids": [...]} names companies to check now; otherwise the
project's monitored companies not checked in the last signals_recheck_days, so
a company shared by several projects is searched once a week."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.discovery import gates
from app.features.companies.enrichment.handler import payload_ids
from app.features.companies.evidence import evidence_rows
from app.features.projects import queries as project_queries
from app.features.signals import queries
from app.features.signals.gather import COUNTS, gather_company
from app.features.spend import search_budget
from app.streaming import emit_event

logger = logging.getLogger(__name__)

# Run stats, all present even when zero.
STATS = (
    "companies",
    "checked",
    "skipped_recent",
    "signals",
    "evidence",
    "funding_flags",
    "exa_searches",
    "exa_cost_dollars",
    "exa_cost_source",
    "budget_skipped",
    *COUNTS,
)
# How far back the LLM is told what is already known, so it adds no repeats.
KNOWN_DAYS = 365


def companies(count: int) -> str:
    return f"{count} {'company' if count == 1 else 'companies'}"


def funding_flags(
    company: dict[str, Any],
    signals: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    # A funding round in the news newer than the stored one (or with no stage
    # stored) is worth a look: Exa invented and missed rounds in the spike.
    # The stored fields stay; a consultant decides. One flag per article.
    stored = company.get("funding_date")
    seen = {u for f in existing for u in f.get("source_urls", [])}
    flags = []
    for signal in signals:
        newer = stored is None or signal["published_at"].date() > stored
        missing = not company.get("funding_stage")
        if signal["kind"] != "funding" or signal["source_url"] in seen:
            continue
        if newer or missing:
            flags.append(
                gates.flag(
                    "funding_newer_in_news",
                    f"News of a funding round on {signal['published_at']:%Y-%m-%d}: "
                    f"{signal['summary']}",
                    {
                        "news_date": signal["published_at"].date(),
                        "stored_date": stored,
                        "stored_stage": company.get("funding_stage"),
                    },
                    [signal["source_url"]],
                )
            )
    return flags


async def save(
    conn: AsyncConnection,
    run: dict[str, Any],
    found: dict[str, Any],
    stats: dict[str, int],
    now: datetime,
) -> None:
    org_id = run["org_id"]
    company_id = found["company"]["id"]
    stats["evidence"] += await company_queries.add_evidence(
        conn, org_id, company_id, evidence_rows(found["evidence"])
    )
    ids = await queries.evidence_ids(
        conn, org_id, company_id, [s["source_url"] for s in found["signals"]]
    )
    stats["signals"] += await queries.add_signals(
        conn,
        org_id,
        company_id,
        [s | {"evidence_id": ids.get(s["source_url"])} for s in found["signals"]],
    )
    link = await company_queries.get_project_company(
        conn, org_id, run["project_id"], company_id
    )
    flags = funding_flags(
        found["company"], found["signals"], (link or {}).get("review_flags") or []
    )
    if link and flags:
        await company_queries.add_review_flags(
            conn, org_id, run["project_id"], company_id, flags
        )
        stats["funding_flags"] += len(flags)
    # A failed search or LLM reply leaves it unchecked, so the next run retries.
    if found["complete"]:
        await queries.mark_checked(conn, org_id, company_id, now)
    for key, value in found["counts"].items():
        stats[key] += value


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, project_id, run_id = run["org_id"], run["project_id"], run["id"]
    settings = get_settings()
    if await project_queries.get_project(conn, org_id, project_id) is None:
        raise ValueError("Project not found")
    now = datetime.now(UTC)
    ids = payload_ids(run["payload"])
    candidates = await queries.list_companies_to_check(conn, org_id, project_id, ids)
    stats = dict.fromkeys(STATS, 0)
    if ids is None:
        recheck_after = now - timedelta(days=settings.signals_recheck_days)
        due = [
            c
            for c in candidates
            if c["signals_checked_at"] is None
            or c["signals_checked_at"] < recheck_after
        ]
        stats["skipped_recent"] = len(candidates) - len(due)
    else:
        due = candidates
    found = due[: settings.signals_max_companies]
    stats["companies"] = len(found)
    span = trace.get_current_span()
    span.set_attribute(
        "signals.selection", "default" if ids is None else f"named: {len(ids)}"
    )
    span.set_attribute("signals.companies", len(found))
    await emit_event(
        conn, org_id, run_id, "progress", f"Checking news for {companies(len(found))}"
    )

    known = await queries.list_signals_since(
        conn, org_id, [c["id"] for c in found], now - timedelta(days=KNOWN_DAYS)
    )
    # Articles must name the company's domain or one of its aliases.
    anchors = {
        c["id"]: [c["domain"]]
        + [
            a["alias_domain"]
            for a in await company_queries.list_aliases(conn, org_id, c["id"])
        ]
        for c in found
    }
    limit = asyncio.Semaphore(settings.signals_concurrency)
    budget = await search_budget.open_budget(conn, org_id)

    async def gather_one(company: dict[str, Any]) -> dict[str, Any]:
        async with limit:
            return await gather_company(
                company,
                anchors[company["id"]],
                known.get(company["id"], []),
                now,
                budget,
            )

    # Lookups run in parallel; writes happen here, one at a time, on the one
    # connection.
    for done, task in enumerate(
        asyncio.as_completed([gather_one(c) for c in found]), 1
    ):
        result = await task
        await save(conn, run, result, stats, now)
        stats["checked"] += int(result["complete"])
        await emit_event(
            conn,
            org_id,
            run_id,
            "progress",
            f"Checked news for {done} of {companies(len(found))}",
            {"done": done, "signals": stats["signals"]},
        )
    await search_budget.record_searches(conn, run, budget)
    stats.update(search_budget.budget_stats(budget))
    if budget["skipped"]:
        await emit_event(
            conn,
            org_id,
            run_id,
            "progress",
            f"Exa budget reached: news for {companies(budget['skipped'])} waits "
            "for the next run",
        )
    logger.info(
        "Checked news for %s of %s companies, %s new signals",
        stats["checked"],
        len(found),
        stats["signals"],
    )
    return stats
