"""FastAPI application factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError

from zeroklip import __version__
from zeroklip.api.middleware import BodyLimit, SecurityHeaders
from zeroklip.config import Settings, get_settings, set_settings
from zeroklip.db import init_engine
from zeroklip.errors import DomainError
from zeroklip.security import crypto

log = logging.getLogger("zeroklip")


def configure_runtime(settings: Settings, create_key: bool = False) -> None:
    set_settings(settings)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    crypto.configure(crypto.load_or_create_key(settings.data_key, settings.key_file, create=create_key))
    init_engine(settings.database_url)


def create_app(settings: Settings | None = None, *, start_scheduler: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_runtime(settings)
    run_scheduler = settings.scheduler if start_scheduler is None else start_scheduler

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if run_scheduler:  # pragma: no cover - exercised manually
            from zeroklip.services import scheduler

            scheduler.start()
        yield
        if run_scheduler:  # pragma: no cover
            from zeroklip.services import scheduler

            scheduler.stop()

    app = FastAPI(
        title="ZeroKlip",
        version=__version__,
        docs_url="/api/docs" if settings.api_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.api_docs else None,
        lifespan=lifespan,
    )

    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)

    @app.exception_handler(IntegrityError)
    async def _integrity(_: Request, exc: IntegrityError):
        log.warning("integrity error: %s", exc.orig)
        return JSONResponse({"detail": "This conflicts with existing data (duplicate number or code, "
                                       "or the record is still in use)"}, status_code=409)

    @app.exception_handler(OperationalError)
    async def _operational(_: Request, exc: OperationalError):
        log.error("database error: %s", exc.orig)
        return JSONResponse({"detail": "The database is busy; please try again"}, status_code=503)

    @app.exception_handler(OverflowError)
    async def _overflow(_: Request, exc: OverflowError):
        # A number too large for the database (e.g. an id of 30 digits in the address): nothing has that id
        return JSONResponse({"detail": "Not found (the number is out of range)"}, status_code=404)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        problems = []
        for error in exc.errors():
            loc = list(error.get("loc", []))
            if len(loc) > 1 and loc[0] in ("body", "query", "path", "header"):
                loc = loc[1:]
            location = ".".join(str(p) for p in loc if p != "body")
            problems.append(f"{location}: {error.get('msg')}" if location else str(error.get("msg")))
        return JSONResponse({"detail": "; ".join(problems) or "Invalid request"}, status_code=422)

    from zeroklip.api import routes

    routes.include_all(app)

    from zeroklip.web import mount_spa

    mount_spa(app, settings.frontend_dist)

    app.add_middleware(SecurityHeaders, hsts=settings.cookie_secure)
    app.add_middleware(BodyLimit, max_bytes=settings.max_request_mb * 1024 * 1024)
    return app
