#!/usr/bin/env bash
set -euo pipefail

# Idempotent one-time PostgreSQL bootstrap for FreshFlow.
#
# Creates three roles and the database, matching Step 5 S3's access design:
#   - freshflow_owner        LOGIN. Owns the database; runs `alembic upgrade`.
#                             Not a superuser and has no CREATEROLE -- it cannot
#                             create freshflow_authresolver itself, which is why
#                             that role is created here, up front, by a real
#                             superuser, rather than from inside a migration.
#   - freshflow_app          LOGIN. The runtime role FastAPI connects as.
#                             NOSUPERUSER, NOBYPASSRLS by design (Step 5 S3):
#                             every tenant table uses FORCE ROW LEVEL SECURITY,
#                             so this role cannot read across tenants even if
#                             application code had a bug.
#   - freshflow_authresolver NOLOGIN, BYPASSRLS. Never connected to directly.
#                             Owns the one legitimate pre-auth unscoped lookup
#                             (the resolve_principal() SQL function added in
#                             migration 0a70f60c13a2) that answers "which
#                             organisation does this login belong to" BEFORE
#                             set_tenant_scope() can be called -- see that
#                             migration's docstring for the chicken-and-egg bug
#                             this fixes, proven empirically against this exact
#                             database.
#
# Run once, as a Postgres superuser, before the first `alembic upgrade head`:
#   sudo -u postgres bash scripts/bootstrap_db.sh
#
# Safe to re-run: every CREATE is guarded, and re-running it against an
# already-bootstrapped database -- the actual state this script was written
# against and verified line-by-line on 2026-12-12 -- is a clean no-op.
#
# This script creates roles and the database only. It does NOT create any
# table -- that is `alembic upgrade head`'s job (run afterwards as
# freshflow_owner), and migration 0a70f60c13a2's job for resolve_principal()
# specifically, which additionally needs freshflow_owner to already be a
# member of freshflow_authresolver (done below) before it can run.

DB_NAME="${FRESHFLOW_DB_NAME:-freshflow}"
OWNER_ROLE="${FRESHFLOW_OWNER_ROLE:-freshflow_owner}"
APP_ROLE="${FRESHFLOW_APP_ROLE:-freshflow_app}"
AUTHRESOLVER_ROLE="${FRESHFLOW_AUTHRESOLVER_ROLE:-freshflow_authresolver}"

OWNER_PASSWORD="${FRESHFLOW_OWNER_PASSWORD:-}"
APP_PASSWORD="${FRESHFLOW_APP_PASSWORD:-}"
GENERATED_OWNER_PW=0
GENERATED_APP_PW=0
if [ -z "$OWNER_PASSWORD" ]; then
  OWNER_PASSWORD="$(openssl rand -base64 24)"
  GENERATED_OWNER_PW=1
fi
if [ -z "$APP_PASSWORD" ]; then
  APP_PASSWORD="$(openssl rand -base64 24)"
  GENERATED_APP_PW=1
fi

# Role existence is checked from the shell (not a psql DO-block variable,
# which cannot see `-v` substitutions inside a dollar-quoted body) so each
# CREATE stays a single, auditable, idempotent statement.
role_exists() {
  psql -tAc "SELECT 1 FROM pg_roles WHERE rolname = '$1'" | grep -q 1
}

if ! role_exists "$OWNER_ROLE"; then
  psql -v ON_ERROR_STOP=1 -c "CREATE ROLE \"${OWNER_ROLE}\" LOGIN PASSWORD '${OWNER_PASSWORD}'"
else
  GENERATED_OWNER_PW=0  # existing role: its password was not changed, so print nothing
fi
if ! role_exists "$APP_ROLE"; then
  psql -v ON_ERROR_STOP=1 -c "CREATE ROLE \"${APP_ROLE}\" LOGIN PASSWORD '${APP_PASSWORD}'"
else
  GENERATED_APP_PW=0
fi
if ! role_exists "$AUTHRESOLVER_ROLE"; then
  psql -v ON_ERROR_STOP=1 -c "CREATE ROLE \"${AUTHRESOLVER_ROLE}\" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS"
fi

psql -v ON_ERROR_STOP=1 -c "GRANT \"${AUTHRESOLVER_ROLE}\" TO \"${OWNER_ROLE}\""

# Backup role (Step 10): FORCE ROW LEVEL SECURITY binds the owner too, so pg_dump needs a
# read-only role that bypasses it. Read rights only (pg_read_all_data), no writes.
BACKUP_ROLE="${FRESHFLOW_BACKUP_ROLE:-freshflow_backup}"
if ! role_exists "$BACKUP_ROLE"; then
  BACKUP_PASSWORD="${FRESHFLOW_BACKUP_PASSWORD:-$(openssl rand -base64 24)}"
  psql -v ON_ERROR_STOP=1 -c "CREATE ROLE \"${BACKUP_ROLE}\" LOGIN BYPASSRLS PASSWORD '${BACKUP_PASSWORD}'"
  [ -z "${FRESHFLOW_BACKUP_PASSWORD:-}" ] && echo "Generated ${BACKUP_ROLE} password (not stored anywhere else -- save it now): ${BACKUP_PASSWORD}"
fi
psql -v ON_ERROR_STOP=1 -c "GRANT pg_read_all_data TO \"${BACKUP_ROLE}\""

# CREATE DATABASE cannot run inside a transaction/DO block, so it is guarded
# from the shell side instead.
if ! psql -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}'" | grep -q 1; then
  createdb -O "$OWNER_ROLE" "$DB_NAME"
fi

psql -v ON_ERROR_STOP=1 -d "$DB_NAME" -v app="$APP_ROLE" -v authresolver="$AUTHRESOLVER_ROLE" <<'SQL'
-- freshflow_app only ever needs to find existing objects migrations created;
-- freshflow_authresolver additionally needs CREATE because migration
-- 0a70f60c13a2 creates resolve_principal() while owned by that role.
GRANT USAGE ON SCHEMA public TO :"app";
GRANT USAGE, CREATE ON SCHEMA public TO :"authresolver";
SQL

echo "Bootstrap complete. Database '${DB_NAME}' owned by '${OWNER_ROLE}'."
echo "Next: set DATABASE_URL / DATABASE_OWNER_URL in .env (see .env.example), then:"
echo "  .venv/bin/alembic -c backend/alembic.ini upgrade head"
if [ "$GENERATED_OWNER_PW" = "1" ]; then
  echo "Generated ${OWNER_ROLE} password (not stored anywhere else -- save it now): ${OWNER_PASSWORD}"
fi
if [ "$GENERATED_APP_PW" = "1" ]; then
  echo "Generated ${APP_ROLE} password (not stored anywhere else -- save it now): ${APP_PASSWORD}"
fi
