#!/usr/bin/env python3
"""Back up the database and the trained-model artefacts, with a manifest to check a
restore against.

    .venv/bin/python scripts/backup.py [--out backups]

Writes <out>/<timestamp>/: freshflow.dump (pg_dump custom format, run as the read-only
backup role from DATABASE_BACKUP_URL), artefacts.zip (ml/artefacts/runs, the models the database
points at) and manifest.json (code version, migration head, row count per table).
pg_dump must be on PATH, or set PG_BIN to its folder (e.g. C:\\Program Files\\PostgreSQL\\16\\bin).

Restore (see docs/RUNBOOK.md): pg_restore into an EMPTY database, unzip artefacts.zip
into ml/artefacts/, then `scripts/backup.py --verify <folder>` against the restored
database compares row counts with the manifest.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from validation_common import REPO_ROOT, code_version

from sqlalchemy import create_engine, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402


def backup_conn_args() -> tuple[dict, list[str]]:
    raw = get_settings().database_backup_url
    if not raw:
        sys.exit("DATABASE_BACKUP_URL is not set. Every table forces row-level security, so pg_dump needs the read-only "
                 "freshflow_backup role: re-run the bootstrap with a backup password, then set DATABASE_BACKUP_URL in .env.")
    url = urlparse(raw.replace("postgresql+psycopg", "postgresql"))
    env = dict(os.environ, PGPASSWORD=unquote(url.password or ""))
    args = ["-h", url.hostname or "localhost", "-p", str(url.port or 5432), "-U", unquote(url.username or ""), "-d", url.path.lstrip("/")]
    return env, args


def tool(name: str) -> str:
    folder = os.environ.get("PG_BIN")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        sys.exit(f"{name} not found: add PostgreSQL's bin folder to PATH or set PG_BIN")
    return found


def snapshot() -> dict:
    """Migration head and row count per table, read as the backup role (which bypasses
    row-level security, so the counts are of the whole database, not one tenant's view)."""
    settings = get_settings()
    engine = create_engine(settings.database_backup_url or settings.database_owner_url)
    with engine.connect() as c:
        head = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
        tables = [r[0] for r in c.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY 1"))]
        counts = {t: c.execute(text(f'SELECT count(*) FROM "{t}"')).scalar() for t in tables}
    engine.dispose()
    if not settings.database_backup_url:
        print("note: DATABASE_BACKUP_URL not set; counts read as the owner may show only rows visible without a tenant scope")
    return {"alembic_head": head, "row_counts": counts}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO_ROOT / "backups"))
    ap.add_argument("--verify", help="a backup folder: compare its manifest with the current database")
    args = ap.parse_args()

    if args.verify:
        saved = json.loads((Path(args.verify) / "manifest.json").read_text())
        now = snapshot()
        diffs = {t: (saved["row_counts"].get(t), n) for t, n in now["row_counts"].items() if saved["row_counts"].get(t) != n}
        ok = not diffs and now["alembic_head"] == saved["alembic_head"]
        print(f"migration head: backup {saved['alembic_head']}, database {now['alembic_head']}")
        print(f"tables compared: {len(now['row_counts'])}; differing: {diffs or 'none'}")
        print("RESTORE VERIFIED" if ok else "RESTORE DOES NOT MATCH THE BACKUP")
        raise SystemExit(0 if ok else 1)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) / stamp
    out.mkdir(parents=True, exist_ok=False)
    env, conn = backup_conn_args()
    subprocess.run([tool("pg_dump"), "-Fc", "-f", str(out / "freshflow.dump"), *conn], env=env, check=True)
    runs = REPO_ROOT / "ml" / "artefacts" / "runs"
    with zipfile.ZipFile(out / "artefacts.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(runs.rglob("*")) if runs.exists() else []:
            if f.is_file():
                z.write(f, f.relative_to(REPO_ROOT / "ml" / "artefacts"))
    manifest = {"created_at": stamp, "code": code_version(), "database": conn[-1], **snapshot()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    total = sum(manifest["row_counts"].values())
    print(f"backup written to {out}: {total} rows in {len(manifest['row_counts'])} tables, migration {manifest['alembic_head']}")


if __name__ == "__main__":
    main()
