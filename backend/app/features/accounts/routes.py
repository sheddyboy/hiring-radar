from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.features.accounts.schemas import MeOut

router = APIRouter(tags=["accounts"])


@router.get("/me")
async def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> MeOut:
    demo = get_settings().demo_mode == "replay"
    return MeOut(**user.model_dump(), demo_mode=demo)
