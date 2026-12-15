"""Individual password access for a loopback R0 staging deployment.

Passwords are PBKDF2 hashes in an operator-owned file, never in source or the browser.
This is a bounded localhost staging choice, not the unselected retailer SSO integration.
The public health probes return no records. X-Demo-User is ignored in staging.
"""
import base64
import binascii
import hashlib
import hmac
import json
import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings


def verify_basic(header: str | None) -> str | None:
    try:
        scheme, credential = (header or "").split(" ", 1)
        if scheme.lower() != "basic":
            return None
        username, password = base64.b64decode(credential, validate=True).decode("utf-8").split(":", 1)
        accounts = json.loads(get_settings().freshflow_accounts_file.read_text())
        record = accounts.get(username)
        # Equal work for unknown users reduces useful username timing differences.
        salt = bytes.fromhex(record["salt"]) if record else b"freshflow-unknown-user"
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000).hex()
        expected = record["digest"] if record else "0" * 64
        return username if hmac.compare_digest(digest, expected) and record else None
    except (ValueError, KeyError, TypeError, OSError, binascii.Error, UnicodeError):
        return None


async def protect_staging(request: Request, call_next):
    if get_settings().freshflow_env == "staging":
        if request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            return JSONResponse({"detail": "Localhost staging only"}, status_code=400)
        origin = request.headers.get("Origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin staging writes are refused"}, status_code=403)
    if get_settings().freshflow_env == "staging" and request.url.path not in {"/healthz", "/readyz"}:
        subject = await run_in_threadpool(verify_basic, request.headers.get("Authorization"))
        if subject is None:
            logging.getLogger("freshflow.auth").warning("staging access denied: %s %s", request.method, request.url.path)
            return JSONResponse({"detail": "Staging authentication required"}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="FreshFlow localhost staging", charset="UTF-8"',
                                         "Cache-Control": "no-store"})
        request.state.authenticated_subject = subject
    response = await call_next(request)
    if get_settings().freshflow_env == "staging":
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
    return response
