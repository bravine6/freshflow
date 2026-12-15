"""FastAPI application (CMP-02). Authenticates requests, enforces tenant/resource/release
grants, validates contracts, and owns the API surface described in Step 5 S4.

Run locally:
    .venv/bin/uvicorn app.main:app --reload --app-dir backend --port 8000
"""
from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.db import engine
from app.core.staging_auth import protect_staging
from app.core.security import get_current_principal

from app.api.routers import audit, exports, forecasts, health, masters, platform, receiving, recommendations, registry, series, sources

logger = logging.getLogger("freshflow.api")

app = FastAPI(
    title="FreshFlow API",
    description="CMP-02 FastAPI application. R0 public-data research only -- see GET /api/platform/release-status.",
    version="0.10.1-rc1",
)
app.middleware("http")(protect_staging)

# Dev-only CORS for the Vite dev server (frontend/vite.config.ts). ADR-003 (hosting/region)
# is still open, so there is no production origin to configure yet -- see
# docs/OPERATING_INSTRUCTIONS.md "Known gaps".
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in get_settings().freshflow_allowed_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(IntegrityError)
def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    """Step 5 S4: "Never make a denied or failed mutation look committed." A constraint
    violation (duplicate idempotency key under different content, a broken FK, etc.) is a
    conflict, not an unhandled 500 -- but we never echo raw database internals back."""
    logger.warning("integrity_error on %s %s: %s", request.method, request.url.path, exc.orig)
    return JSONResponse(status_code=409, content={"error": "conflict", "detail": "the request conflicts with existing state (e.g. a reused idempotency key with different content)"})


app.include_router(health.router, prefix="/api")
app.include_router(platform.router, prefix="/api")
app.include_router(sources.router, prefix="/api")
app.include_router(series.router, prefix="/api")
app.include_router(registry.router, prefix="/api")
app.include_router(masters.router, prefix="/api")
app.include_router(forecasts.router, prefix="/api")
app.include_router(recommendations.router, prefix="/api")
app.include_router(exports.router, prefix="/api")
app.include_router(receiving.router, prefix="/api")
app.include_router(audit.router, prefix="/api")


@app.get("/healthz", include_in_schema=False)
def liveness():
    return {"status": "alive", "release_mode": "R0", "version": app.version}


@app.get("/readyz", include_in_schema=False)
def readiness():
    try:
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        return {"status": "ready", "schema_revision": revision, "release_mode": "R0"}
    except Exception:
        return JSONResponse({"status": "not_ready"}, status_code=503)


@app.get("/api/session")
def current_session(principal=Depends(get_current_principal)):
    return {"externalSubject": str(principal.user_id), "displayName": principal.display_name,
            "roleHint": principal.role.value, "localDemo": get_settings().freshflow_env == "local"}


@app.get("/")
def root():
    if get_settings().freshflow_static_dir:
        return FileResponse(get_settings().freshflow_static_dir / "index.html")
    return {"service": "freshflow-api", "release_mode": "R0", "docs": "/docs"}


class ResearchStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            if error.status_code == 404 and "." not in path.rsplit("/", 1)[-1]:
                return await super().get_response("index.html", scope)
            raise


if get_settings().freshflow_static_dir:
    app.mount("/", ResearchStaticFiles(directory=get_settings().freshflow_static_dir, html=True), name="frontend")
