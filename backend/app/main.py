from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.feed import router as feed_router
from app.api.mcp import router as mcp_router
from app.api.routes import router
from app.config import get_settings
from app.core.redact import RedactingFilter
from app.core.retention import purge
from app.db import init_db, sessions

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactingFilter())

log = logging.getLogger("switchboard")


async def _retention_loop() -> None:
    """Delete run logs past each organisation's retention period, plus expired sessions/invites, hourly."""
    while True:
        try:
            with sessions()() as db:
                counts = await asyncio.to_thread(purge, db)
            if any(counts.values()):
                log.info("Retention purge: %s", counts)
        except Exception:  # keep the loop alive
            log.exception("Retention purge failed")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    task = asyncio.create_task(_retention_loop())
    try:
        yield
    finally:
        task.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Switchboard", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Requested-With"],
        allow_credentials=True,
    )

    @app.middleware("http")
    async def harden(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if int(request.headers.get("content-length") or 0) > 64_000:
            return Response("Request body too large", status_code=413)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/api"):
            resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        return resp

    app.include_router(auth_router)
    app.include_router(feed_router)
    app.include_router(mcp_router)
    app.include_router(router)
    return app


app = create_app()
