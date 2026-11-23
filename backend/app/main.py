import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import get_engine
from app.integrations.http import close_http_client
from app.logging import request_id_middleware, setup_logging
from app.routers import ROUTERS
from app.tracing import setup_tracing, shutdown_tracing

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    logger.info("API starting")
    yield
    await close_http_client()
    await get_engine().dispose()
    shutdown_tracing()
    logger.info("API stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings)
    setup_tracing(settings)
    # FastAPI traces every request natively once a tracer provider exists.
    # Phoenix is for runs and LLM work, so request spans stay off.
    app = FastAPI(title="Hiring Radar", lifespan=lifespan, telemetry={"tracing": False})
    app.middleware("http")(request_id_middleware)
    # Added last so it runs first and answers preflights. Bearer tokens only, so
    # no cookies and no allow_credentials.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
        expose_headers=["X-Request-ID"],
    )
    for router in ROUTERS:
        app.include_router(router)
    return app


app = create_app()
