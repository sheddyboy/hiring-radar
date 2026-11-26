from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.features.accounts.schemas import MeOut
from app.features.contacts.access import people_allowed

router = APIRouter(tags=["accounts"])


@router.get("/me")
async def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> MeOut:
    settings = get_settings()
    demo = settings.demo_mode == "replay"
    live = demo and settings.demo_live_llm
    return MeOut(
        **user.model_dump(),
        demo_mode=demo,
        demo_live_llm=live,
        people_features=people_allowed(user),
    )
