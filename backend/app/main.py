"""FastAPI application.

A single process serves the API **and** the built frontend: that is what
makes it possible to ship a single Docker image, on a single port, with no
reverse proxy to configure (specification §3). In development,
``frontend_dist`` is absent: the Vite server serves the frontend and this
process only answers on ``/api``.
"""

from __future__ import annotations

import asyncio
import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.ai import admin_router as ai_admin_router  # StitchHaven (ADR 0026)
from app.api.ai import router as ai_router  # StitchHaven (ADR 0026)
from app.api.auth import router as auth_router
from app.api.backup import router as backup_router
from app.api.comfort import router as comfort_router
from app.api.create import router as create_router
from app.api.edit import router as edit_router
from app.api.exports import router as exports_router
from app.api.formats import router as formats_router
from app.api.health import router as health_router
from app.api.imports import router as imports_router
from app.api.mcp import router as mcp_router  # StitchHaven (ADR 0035)
from app.api.patterns import router as patterns_router
from app.api.people import admin_router as people_admin_router
from app.api.people import invite_router, share_router
from app.api.photo_groups import router as photo_groups_router  # StitchHaven (ADR 0023)
from app.api.photo_key import router as photo_key_router  # StitchHaven (ADR 0022)
from app.api.photo_parts import router as photo_parts_router  # StitchHaven (ADR 0024)
from app.api.pk_import import router as pk_import_router  # StitchHaven (ADR 0018)
from app.api.progress_import import router as progress_import_router
from app.api.recipes import router as recipes_router
from app.api.symbols import router as symbols_router
from app.api.threads import router as threads_router
from app.api.watch_folder import router as watch_folder_router  # StitchHaven (ADR 0033)
from app.auth.deps import require_admin, require_user
from app.auto_backup import run_auto_backup_loop
from app.config import get_settings
from app.db import get_session_factory
from app.migrations import upgrade_to_head
from app.models_auth import User
from app.ownership import claim_unowned
from app.security_headers import install_security_headers
from app.threads import seed_thread_catalogue
from app.watch_folder import run_watch_loop  # StitchHaven (ADR 0033)

logger = logging.getLogger(__name__)

# Vite writes application files under `assets/` with a hash in the name:
# their content never changes for a given URL.
_IMMUTABLE_PREFIXES = ("assets/",)

# These files drive the PWA update. Caching them would prevent an already
# installed device from receiving a new version.
_NEVER_CACHED = frozenset(
    {"index.html", "sw.js", "registerSW.js", "manifest.webmanifest", "workbox-window.prod.es5.js"}
)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.ensure_directories()
    if settings.run_migrations_on_startup:
        upgrade_to_head()
        # StitchHaven (phase 0.5): load the shipped thread lists (keeps calibration).
        with get_session_factory()() as session:
            seed_thread_catalogue(session)
            # StitchHaven (ADR 0011): charts from before accounts belong to the first admin.
            first_admin = session.scalars(
                select(User).where(User.is_admin.is_(True)).order_by(User.created_at)
            ).first()
            if first_admin is not None:
                claim_unowned(session, first_admin.id)
                session.commit()
    logger.info(
        "StitchHaven %s ready — data in %s", settings.app_version, settings.data_dir
    )

    task: asyncio.Task[None] | None = None
    if settings.run_auto_backup_loop:
        task = asyncio.create_task(
            run_auto_backup_loop(get_session_factory(), settings.backups_dir)
        )
    # StitchHaven (ADR 0033): the watch folder.
    watch: asyncio.Task[None] | None = None
    if settings.run_watch_loop:
        watch = asyncio.create_task(run_watch_loop(get_session_factory(), settings))

    yield

    if task is not None:
        task.cancel()
        await task
    if watch is not None:
        watch.cancel()
        await watch


def _cache_headers(relative_path: str) -> dict[str, str]:
    if relative_path in _NEVER_CACHED:
        return {"Cache-Control": "no-cache"}
    if relative_path.startswith(_IMMUTABLE_PREFIXES):
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    return {"Cache-Control": "public, max-age=3600"}


def _register_frontend(app: FastAPI, dist_dir: Path) -> None:
    # Without this registration, the manifest is served as `text/plain` and
    # Safari refuses to install the PWA on the home screen.
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    dist = dist_dir.resolve()

    @app.get("/{requested_path:path}", include_in_schema=False)
    def serve_frontend(requested_path: str) -> FileResponse:
        # A non-existent API route must remain a JSON error. Without this
        # guard, it would return the application's HTML shell and the client
        # would see an incomprehensible JSON parsing error.
        if requested_path == "api" or requested_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Unknown API route")

        candidate = (dist / requested_path).resolve()
        if candidate.is_relative_to(dist) and candidate.is_file():
            return FileResponse(candidate, headers=_cache_headers(requested_path))

        # Any other URL is an application route handled on the client.
        index = dist / "index.html"
        if not index.is_file():
            raise HTTPException(
                status_code=404,
                detail="Frontend not built: run `npm run build` in frontend/.",
            )
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def _register_api_docs(app: FastAPI) -> None:
    """StitchHaven: the OpenAPI schema, for signed-in users only. No Swagger page: it
    loads scripts from a CDN, which the self-hosting rule and the CSP both forbid."""
    from fastapi.responses import JSONResponse

    @app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(require_user)])
    def openapi_schema() -> JSONResponse:
        return JSONResponse(app.openapi())


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="StitchHaven",
        version=settings.app_version,
        summary="Self-hosted API for tracking and making cross-stitch charts.",
        lifespan=lifespan,
        # StitchHaven: API docs only for signed-in users (SECURITY.md), see below.
        docs_url=None,
        openapi_url=None,
        redoc_url=None,
    )

    # StitchHaven: health and auth are public; everything else needs a login (ADR 0002).
    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    # StitchHaven (ADR 0011): accounts (admins only), invite links (public, throttled)
    # and sharing (signed in).
    app.include_router(people_admin_router, prefix="/api", dependencies=[Depends(require_admin)])
    app.include_router(invite_router, prefix="/api")
    protected = [Depends(require_user)]
    app.include_router(patterns_router, prefix="/api", dependencies=protected)
    app.include_router(imports_router, prefix="/api", dependencies=protected)
    app.include_router(recipes_router, prefix="/api", dependencies=protected)
    # StitchHaven (ADR 0011): a full backup holds everyone's charts, so admins only.
    app.include_router(backup_router, prefix="/api", dependencies=[Depends(require_admin)])
    # StitchHaven (phase 0.3): chart files (OXS, XSD, PAT, .stitchhaven).
    app.include_router(formats_router, prefix="/api", dependencies=protected)
    # StitchHaven (phase 0.4): settings, parking, unpick, stats by day.
    app.include_router(comfort_router, prefix="/api", dependencies=protected)
    # StitchHaven (phase 0.5): threads, calibration, stash, shopping list.
    app.include_router(threads_router, prefix="/api", dependencies=protected)
    # StitchHaven (phase 0.6): Create mode (picture → chart).
    app.include_router(create_router, prefix="/api", dependencies=protected)
    app.include_router(share_router, prefix="/api", dependencies=protected)
    # StitchHaven (phase 0.7): PDF, PNG and CSV downloads.
    app.include_router(exports_router, prefix="/api", dependencies=protected)
    app.include_router(edit_router, prefix="/api", dependencies=protected)
    app.include_router(symbols_router, prefix="/api", dependencies=protected)
    # StitchHaven (phase 0.8): progress from other apps (screenshots, paper charts).
    app.include_router(progress_import_router, prefix="/api", dependencies=protected)
    app.include_router(pk_import_router, prefix="/api", dependencies=protected)
    app.include_router(photo_key_router, prefix="/api", dependencies=protected)
    app.include_router(photo_groups_router, prefix="/api", dependencies=protected)
    app.include_router(photo_parts_router, prefix="/api", dependencies=protected)
    app.include_router(ai_router, prefix="/api", dependencies=protected)
    app.include_router(ai_admin_router, prefix="/api", dependencies=[Depends(require_admin)])
    app.include_router(watch_folder_router, prefix="/api", dependencies=protected)
    app.include_router(mcp_router, dependencies=protected)  # StitchHaven: /mcp (ADR 0035)
    _register_api_docs(app)
    install_security_headers(app, settings.frontend_dist)

    # Registered last: the catch-all route must never shadow an API route.
    if settings.frontend_dist is not None:
        _register_frontend(app, settings.frontend_dist)
    else:
        logger.info("No built frontend configured — the backend only serves /api.")

    return app


app = create_app()
