"""FastAPI application (CMP-02). Authenticates requests, enforces tenant/resource/release
grants, validates contracts, and owns the API surface described in Step 5 S4.

Run locally:
    .venv/bin/uvicorn app.main:app --reload --app-dir backend --port 8000
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.routers import audit, exports, forecasts, health, masters, platform, receiving, recommendations, registry, series, sources

logger = logging.getLogger("freshflow.api")

app = FastAPI(
    title="FreshFlow API",
    description="CMP-02 FastAPI application. R0 public-data research only -- see GET /api/platform/release-status.",
    version="0.1.0",
)

# Dev-only CORS for the Vite dev server (frontend/vite.config.ts). ADR-003 (hosting/region)
# is still open, so there is no production origin to configure yet -- see
# docs/OPERATING_INSTRUCTIONS.md "Known gaps".
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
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


@app.get("/")
def root() -> dict:
    return {"service": "freshflow-api", "release_mode": "R0", "docs": "/docs"}
