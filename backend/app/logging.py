import json
import logging
import sys
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from fastapi import Request, Response

from app.config import Settings

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
org_id_var: ContextVar[str | None] = ContextVar("org_id", default=None)
project_id_var: ContextVar[str | None] = ContextVar("project_id", default=None)
run_id_var: ContextVar[str | None] = ContextVar("run_id", default=None)

CONTEXT_VARS = {
    "request_id": request_id_var,
    "org_id": org_id_var,
    "project_id": project_id_var,
    "run_id": run_id_var,
}

TEXT_FORMAT = (
    "%(asctime)s %(levelname)s %(name)s "
    "[req=%(request_id)s org=%(org_id)s project=%(project_id)s run=%(run_id)s] "
    "%(message)s"
)


def add_context(record: logging.LogRecord) -> bool:
    for name, var in CONTEXT_VARS.items():
        setattr(record, name, var.get())
    return True


def format_json(record: logging.LogRecord) -> str:
    data = {
        "time": record.created,
        "level": record.levelname,
        "logger": record.name,
        "message": record.getMessage(),
    }
    for name in CONTEXT_VARS:
        value = getattr(record, name, None)
        if value is not None:
            data[name] = value
    if record.exc_info:
        data["exc_info"] = logging.Formatter().formatException(record.exc_info)
    return json.dumps(data)


def setup_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(add_context)
    formatter = logging.Formatter(TEXT_FORMAT)
    if settings.env == "production":
        formatter.format = format_json
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level)


async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    token = request_id_var.set(request_id)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = request_id
    return response
