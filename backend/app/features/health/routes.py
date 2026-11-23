from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db import get_conn

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/db")
async def health_db(
    conn: Annotated[AsyncConnection, Depends(get_conn)],
) -> dict[str, str]:
    await conn.execute(text("SELECT 1"))
    return {"status": "ok"}
