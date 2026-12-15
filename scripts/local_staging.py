#!/usr/bin/env python3
"""Localhost-only R0 staging. Run setup, build, check, then serve; no cloud deployment."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import logging
import os
import secrets
import signal
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def load_stage(path):
    from dotenv import load_dotenv
    if not path.is_file():
        raise SystemExit("Run scripts/local_staging.py setup first.")
    load_dotenv(path, override=True)


def setup(args):
    from dotenv import dotenv_values, load_dotenv, set_key
    source = ROOT / ".env"
    if not source.is_file():
        raise SystemExit("Configure your PostgreSQL URLs in .env first. Setup never creates fictional business rows.")
    values = dict(dotenv_values(source))
    load_dotenv(source, override=True)
    os.environ["FRESHFLOW_ENV"] = "local"
    from app.core.db import SessionLocal, set_tenant_scope
    from app.models.enums import RoleCode
    from app.models.identity import Organisation, RoleGrant, UserAccount
    from sqlalchemy import select

    subject = args.subject or input("Your staging username: ").strip()
    name = args.display_name or input("Your real display name: ").strip()
    if not subject or ":" in subject or not name:
        raise SystemExit("A username without ':' and a real display name are required.")
    password = os.environ.get(args.password_env) if args.password_env else getpass.getpass("Choose a staging password (12+ characters): ")
    if not password or len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if not args.password_env and password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords differ.")

    state = ROOT / ".staging"
    state.mkdir(mode=0o700, exist_ok=True)
    manifest_path = ROOT / "data/manifests/bootstrap_identity.json"
    org = args.organisation_id
    if not org and manifest_path.is_file():
        org = json.loads(manifest_path.read_text())["organisation_id"]
    org_id = uuid.UUID(org) if org else uuid.uuid4()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        set_tenant_scope(db, str(org_id))
        organisation = db.get(Organisation, org_id)
        if organisation is None:
            organisation = Organisation(entity_id=org_id, name=f"{name} — FreshFlow research workspace", created_at=now)
            db.add(organisation)
            db.flush()
        user = db.execute(select(UserAccount).where(UserAccount.organisation_id == org_id, UserAccount.external_subject == subject)).scalars().first()
        if user is None:
            user = UserAccount(organisation_id=org_id, external_subject=subject, display_name=name)
            db.add(user)
            db.flush()
            db.add(RoleGrant(organisation_id=org_id, user_id=user.entity_id, role=RoleCode.ADMIN, granted_at=now))
        db.commit()

    accounts_path = state / "accounts.json"
    accounts = json.loads(accounts_path.read_text()) if accounts_path.exists() else {}
    salt = secrets.token_bytes(16)
    accounts[subject] = {"salt": salt.hex(), "digest": hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000).hex()}
    accounts_path.write_text(json.dumps(accounts, indent=2) + "\n", encoding="utf-8")
    os.chmod(accounts_path, 0o600)
    # The original .env is left intact. No dev identity selector is enabled in staging.
    values.update(FRESHFLOW_ENV="staging", FRESHFLOW_SECRET_KEY=secrets.token_urlsafe(48),
                  FRESHFLOW_ACCOUNTS_FILE=str(accounts_path), FRESHFLOW_STATIC_DIR=str(ROOT / "frontend/dist"),
                  FRESHFLOW_ORGANISATION_ID=str(org_id))
    args.env_file.touch(mode=0o600, exist_ok=True)
    for key, value in values.items():
        if value is not None:
            set_key(str(args.env_file), key, str(value))
    os.chmod(args.env_file, 0o600)
    print("Individual localhost access configured. Existing research records remain in the configured database.")
    print("Next: python scripts/local_staging.py build")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "build", "migrate", "check", "serve", "monitor"])
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.staging")
    parser.add_argument("--subject")
    parser.add_argument("--display-name")
    parser.add_argument("--organisation-id")
    parser.add_argument("--password-env", help="For controlled automation only; interactive entry is the default")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--install", action="store_true", help="npm ci before building")
    parser.add_argument("--without-worker", action="store_true")
    args = parser.parse_args()
    args.env_file = args.env_file.resolve()
    os.chdir(ROOT)
    if args.command == "setup":
        setup(args)
        return 0
    load_stage(args.env_file)
    if args.command == "build":
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("Install Node.js/npm, then rerun build.")
        env = {**os.environ, "VITE_FRESHFLOW_STAGING": "true"}
        if args.install or not (ROOT / "frontend/node_modules").exists():
            subprocess.run([npm, "ci"], cwd=ROOT / "frontend", env=env, check=True)
        subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", env=env, check=True)
        index = ROOT / "frontend/dist/index.html"
        (ROOT / ".staging/frontend_build.json").write_text(json.dumps({
            "built_at": datetime.now(timezone.utc).isoformat(), "staging_auth": True,
            "index_sha256": hashlib.sha256(index.read_bytes()).hexdigest(),
        }, indent=2) + "\n")
        return 0
    if args.command == "migrate":
        return subprocess.run([sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], cwd=ROOT).returncode
    if args.command == "monitor":
        return subprocess.run([sys.executable, "scripts/monitor.py"], cwd=ROOT).returncode

    from app.core.config import get_settings
    from app.core.db import SessionLocal, set_tenant_scope
    from sqlalchemy import text
    settings = get_settings()
    org_id = uuid.UUID(os.environ["FRESHFLOW_ORGANISATION_ID"])
    with SessionLocal() as db:
        set_tenant_scope(db, str(org_id))
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        expected = ScriptDirectory.from_config(Config(str(ROOT / "backend/alembic.ini"))).get_current_head()
        if revision != expected:
            raise SystemExit("Schema is not at release head; back up, then run the migrate command.")
        tables = ("sales_observation", "availability_observation", "store", "product_master", "supplier", "model_version", "forecast_run")
        counts = {table: db.execute(text(f"SELECT count(*) FROM {table} WHERE organisation_id=:org"), {"org": org_id}).scalar_one() for table in tables}
    build_manifest = ROOT / ".staging/frontend_build.json"
    index = settings.freshflow_static_dir / "index.html"
    if not build_manifest.exists() or not index.exists():
        raise SystemExit("Build the staging frontend first.")
    build = json.loads(build_manifest.read_text())
    if not build.get("staging_auth") or build["index_sha256"] != hashlib.sha256(index.read_bytes()).hexdigest():
        raise SystemExit("Frontend build differs from the recorded staging build; rebuild it.")
    if args.command == "check":
        print(json.dumps({"status": "ready", "release_mode": "R0", "schema_revision": revision, "actual_counts": counts,
                          "retailer_pilot": "pending", "procurement": "blocked"}, indent=2))
        return 0

    import uvicorn
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), logging.FileHandler(logs / "api.log")])
    worker = None
    # Uvicorn re-raises termination signals after restoring the original handler.
    # Convert that signal to an exception so our finally block also stops the worker.
    def stop_requested(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop_requested)
    try:
        if not args.without_worker:
            worker = subprocess.Popen([sys.executable, str(ROOT / "scripts/run_import_jobs.py"), "--env-file", str(args.env_file)])
        print(f"FreshFlow R0 staging: http://localhost:{args.port} (loopback only). Ctrl+C stops API and worker.")
        log_config = {"version": 1, "disable_existing_loggers": False,
            "formatters": {"default": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
            "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "default"},
                         "file": {"class": "logging.FileHandler", "formatter": "default", "filename": str(logs / "api.log")}},
            "loggers": {name: {"handlers": ["console", "file"], "level": "INFO", "propagate": False}
                        for name in ("uvicorn", "uvicorn.error", "uvicorn.access")}}
        uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, workers=1, proxy_headers=False, log_config=log_config)
    finally:
        if worker is not None:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()


if __name__ == "__main__":
    raise SystemExit(main())
