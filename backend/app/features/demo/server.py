"""Refuse work this server's worker would never run (25 Nov review, finding 9).

Routes that queue a run call this first, before writing anything, so a demo
org on a live server (or a real org on a replay server) gets a clear 409
instead of a run that waits in the queue forever.
"""

from fastapi import HTTPException, status

from app.auth import CurrentUser
from app.features.demo.limits import wrong_server


def require_run_server(user: CurrentUser) -> None:
    reason = wrong_server(user.org_is_demo)
    if reason:
        raise HTTPException(status.HTTP_409_CONFLICT, reason)
