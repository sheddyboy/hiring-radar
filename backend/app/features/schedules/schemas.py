from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# Discovery costs LLM calls, so it is never more often than daily.
DiscoveryFrequency = Literal["daily", "weekly", "manual"]
RefreshFrequency = Literal[
    "every_4_hours", "every_12_hours", "daily", "weekly", "manual"
]
# HH:MM, 24-hour, UK time.
RUN_TIME_PATTERN = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


class OrgScheduleIn(BaseModel):
    discovery_frequency: DiscoveryFrequency
    refresh_frequency: RefreshFrequency
    run_time: str = Field(pattern=RUN_TIME_PATTERN)
    # Monday = 0.
    weekly_day: int = Field(ge=0, le=6)


class OrgScheduleOut(OrgScheduleIn):
    updated_by: UUID | None
    updated_at: datetime | None
    # SCHEDULES_ENABLED for this environment, not an org setting.
    schedules_enabled: bool
