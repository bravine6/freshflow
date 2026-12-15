#!/usr/bin/env python3
"""Consistent PostgreSQL backup and restore into a NEW '*_restore' database.
Stop localhost API/worker before restoring. The working database is never overwritten.
PostgreSQL administrative access is used only by this recovery command.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pg_tool(name):
    folder = os.environ.get("PG_BIN")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found; set PG_BIN to your PostgreSQL bin folder.")
    return found


def snapshot(connection):
    from sqlalchemy import text
    tables = connection.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")).scalars().all()
    quote = connection.dialect.identifier_preparer.quote
    counts = {table: connection.execute(text(f"SELECT count(*) FROM {quote(table)}")).scalar_one() for table in tables}
    sales = connection.execute(text("SELECT coalesce(sum(sale_amount_source_scale),0)::text FROM sales_observation")).scalar_one()
    flags = connection.execute(text("SELECT coalesce(sum(raw_stockout_flag),0)::text FROM availability_observation")).scalar_one()
    files = [dict(row) for row in connection.execute(text("SELECT filename,sha256,byte_count::text AS byte_count FROM source_file ORDER BY sha256,entity_id")).mappings()]
    forecasts = connection.execute(text("SELECT coalesce(sum(value_normalised_scale),0)::text FROM forecast_value")).scalar_one()
    return {"counts": counts, "sales_total": sales, "stockout_flags_total": flags, "forecast_total": forecasts, "source_files": files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backup", "restore-check"])
    parser.add_argument("--env-file", default=".env.staging")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--target", help="NEW database name ending in _restore")
    parser.add_argument("--admin-user", default="postgres")
    args = parser.parse_args()
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    values = dotenv_values(ROOT / args.env_file)
    configured_backup = os.environ.get("FRESHFLOW_BACKUP_URL") or (values.get("DATABASE_BACKUP_URL") if args.command == "backup" else None)
    url = make_url(configured_backup or values.get("DATABASE_URL") or "")
    if not url.database or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Recovery is restricted to a configured localhost database.")
    if not configured_backup:
        url = url.set(username=args.admin_user, password=getpass.getpass("PostgreSQL recovery password: "))
    url = url.set(drivername="postgresql+psycopg")
    process_env = {**os.environ, "PGHOST": url.host, "PGPORT": str(url.port or 5432),
                   "PGUSER": url.username, "PGPASSWORD": url.password or "", "PGDATABASE": url.database}
    for key, value in url.query.items():
        if key in {"sslmode", "sslrootcert", "sslcert", "sslkey"}:
            process_env["PG" + key.upper()] = str(value)
    engine = create_engine(url)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if args.command == "backup":
        backup = args.backup or ROOT / "backups" / stamp
        backup.mkdir(parents=True, exist_ok=False)
        with engine.connect() as connection:
            connection.exec_driver_sql("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
            token = connection.execute(text("SELECT pg_export_snapshot()")).scalar_one()
            before = snapshot(connection)
            subprocess.run([pg_tool("pg_dump"), "--format=custom", "--snapshot", token, "--file", str(backup / "database.dump")],
                           env=process_env, check=True)
        model_root = ROOT / "ml/artefacts/runs"
        if model_root.exists():
            shutil.copytree(model_root, backup / "models")
        manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "source_database": url.database,
                    "snapshot": before, "files": {file.relative_to(backup).as_posix(): digest(file)
                        for file in backup.rglob("*") if file.is_file()},
                    "scope": "database and trained run artefacts; source Parquet bytes remain separately hash-verified",
                    "release": "0.10.1-rc1 R0 localhost"}
        (backup / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
        print(f"Backup written: {backup}")
        return 0

    if args.backup is None or not args.target or not args.target.endswith("_restore") or args.target == url.database:
        raise SystemExit("restore-check requires --backup and a NEW, different --target ending in _restore.")
    backup = args.backup.resolve()
    manifest = json.loads((backup / "manifest.json").read_text())
    for relative, expected in manifest["files"].items():
        path = (backup / relative).resolve()
        if not path.is_relative_to(backup) or digest(path) != expected:
            raise SystemExit("Backup integrity check failed; nothing restored.")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        if connection.execute(text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": args.target}).first():
            raise SystemExit("Target already exists. Restore-check never overwrites a database.")
        name = connection.dialect.identifier_preparer.quote_identifier(args.target)
        connection.exec_driver_sql(f"CREATE DATABASE {name}")
    subprocess.run([pg_tool("pg_restore"), "--exit-on-error", "--dbname", args.target, str(backup / "database.dump")],
                   env=process_env, check=True)
    restored = create_engine(url.set(database=args.target))
    with restored.connect() as connection:
        after = snapshot(connection)
    if after != manifest["snapshot"]:
        raise SystemExit("Restored row counts/totals/source hashes differ; inspect before use.")
    proof = {"status": "Passed", "target": args.target, "checked_at": datetime.now(timezone.utc).isoformat(),
             "verified": "all public table counts, sales/stockout/forecast totals, source file hashes, backup file hashes",
             "model_artefact_files_checked": sum(key.startswith("models/") for key in manifest["files"]),
             "working_database_overwritten": False}
    (backup / f"restore-check-{stamp}.json").write_text(json.dumps(proof, indent=2) + "\n")
    print(json.dumps(proof, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
