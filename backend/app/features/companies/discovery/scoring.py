"""Fit scores for candidates that passed the gates, in batches of 10."""

from typing import Any

from app.config import get_settings
from app.features.companies.discovery import prompts
from app.features.companies.discovery.shapes import FitScoreList, ScoredReason
from app.integrations.llm import call_llm
from app.tracing import chain_span, set_json_output

BATCH = 10


def clean_reasons(
    reasons: list[ScoredReason], evidence_urls: set[str]
) -> list[dict[str, Any]]:
    # Scores always carry reasons, and a reason only links evidence we hold.
    return [
        {
            "reason": r.reason.strip(),
            "evidence_url": r.evidence_url if r.evidence_url in evidence_urls else None,
        }
        for r in reasons
        if r.reason.strip()
    ]


async def score_candidates(
    criteria: dict[str, Any], candidates: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    # Returns the scored candidates (with fit_score, fit_reasons) and counts.
    # A candidate with no reasons is not scored; batches past the cap wait
    # for a later run.
    batches = [candidates[i : i + BATCH] for i in range(0, len(candidates), BATCH)]
    cap = get_settings().discovery_score_batches
    counts: dict[str, int] = {"scored": 0, "unscored": 0}
    scored: list[dict[str, Any]] = []
    with chain_span("discovery.score", f"{len(candidates)} companies") as span:
        for number, batch in enumerate(batches):
            if number >= cap:
                counts["unscored"] += len(batch)
                continue
            messages = prompts.score_fit(criteria, batch)
            result, usage = await call_llm("score_fit", "smart", FitScoreList, messages)
            for key, value in usage.items():
                counts[key] = counts.get(key, 0) + value
            by_domain = (
                {s.domain.strip().lower(): s for s in result.scores} if result else {}
            )
            for candidate in batch:
                score = by_domain.get(candidate["domain"])
                urls = prompts.evidence_urls(candidate)
                reasons = clean_reasons(score.reasons, urls) if score else []
                if not reasons:
                    counts["unscored"] += 1
                    continue
                fit = max(0, min(100, score.score))
                scored.append({**candidate, "fit_score": fit, "fit_reasons": reasons})
                counts["scored"] += 1
        set_json_output(span, {c["domain"]: c["fit_score"] for c in scored})
    return scored, counts
