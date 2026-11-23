from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ExaBudgetIn(BaseModel):
    # None goes back to the EXA_MONTHLY_BUDGET_DOLLARS default.
    monthly_budget_dollars: float | None = Field(default=None, ge=0, le=10000)


class ExaBudgetOut(BaseModel):
    monthly_budget_dollars: float
    # True when the org has saved no figure of its own.
    is_default: bool
    default_dollars: float


class SpendLineOut(BaseModel):
    calls: int
    dollars: float


class KindSpendOut(SpendLineOut):
    kind: str


class ProjectSpendOut(SpendLineOut):
    # None for calls with no project (or whose project was deleted).
    project_id: UUID | None
    project_name: str | None


class ExaCallOut(BaseModel):
    id: UUID
    kind: str
    status: str
    cost_dollars: float
    cost_source: str
    project_id: UUID | None
    project_name: str | None
    run_id: UUID | None
    dashboard_url: str | None
    created_at: datetime


class SpendSummaryOut(BaseModel):
    month_start: datetime
    monthly_budget_dollars: float
    spent_dollars: float
    # The part of spent_dollars that is our estimate, not Exa's figure.
    estimated_dollars: float
    by_kind: list[KindSpendOut]
    by_project: list[ProjectSpendOut]
    recent: list[ExaCallOut]
