"""How many companies a discovery run may ask Exa for. Pure: no I/O.

Exa reports a search's cost only once it has finished, so the count is the
lever: it is capped by the per-run budget, the org's monthly budget left,
and a hard maximum, each divided by the per-company estimate. monthly_cap is
the org's cap (spend.monthly_cap), not the settings default.
"""

import math

from app.config import Settings


def discovery_count(
    target: int, month_spent: float, monthly_cap: float, settings: Settings
) -> tuple[int, str | None]:
    # Returns (count, capped_by); count 0 means the monthly budget is used up.
    per_item = settings.exa_cost_per_item_estimate
    left = monthly_cap - month_spent
    caps = {
        "max_count": settings.exa_discovery_max_count,
        "run_budget": math.floor(settings.exa_run_budget_dollars / per_item),
        "monthly_budget": max(0, math.floor(left / per_item)),
    }
    count, capped_by = target, None
    for reason, cap in caps.items():
        if cap < count:
            count, capped_by = cap, reason
    return count, capped_by


def estimate_cost(progress: dict[str, int], settings: Settings) -> float:
    # A running search's cost so far, from what Exa has analysed and found.
    return (
        progress.get("analyzed", 0) * settings.exa_cost_per_analyzed_estimate
        + progress.get("found", 0) * settings.exa_cost_per_item_estimate
    )


def spend_cap(
    month_spent: float, monthly_cap: float, settings: Settings
) -> tuple[float, str]:
    # The most one search may cost: the run budget, or what is left of the
    # month's if that is less. Returns (dollars, the stop reason it gives).
    left = max(0.0, monthly_cap - month_spent)
    if left < settings.exa_run_budget_dollars:
        return left, "monthly_budget"
    return settings.exa_run_budget_dollars, "run_budget"
