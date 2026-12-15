-- Cross-platform, idempotent PostgreSQL bootstrap for FreshFlow -- the same
-- roles, database and grants as scripts/bootstrap_db.sh (see that file for
-- why each role exists), runnable anywhere psql runs, including Windows
-- PowerShell. Run once as a Postgres superuser, choosing your own passwords:
--
--   psql -U postgres -v owner_pw=CHOOSE_ONE -v app_pw=CHOOSE_ANOTHER -f scripts/bootstrap_db.sql
--
-- Safe to re-run: existing roles and the existing database are left alone
-- (their passwords are not changed).

\set ON_ERROR_STOP on

\if :{?owner_pw}
\else
  \echo 'Missing -v owner_pw=... (the password for freshflow_owner)'
  \quit
\endif
\if :{?app_pw}
\else
  \echo 'Missing -v app_pw=... (the password for freshflow_app)'
  \quit
\endif

SELECT format('CREATE ROLE freshflow_owner LOGIN PASSWORD %L', :'owner_pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'freshflow_owner') \gexec

SELECT format('CREATE ROLE freshflow_app LOGIN PASSWORD %L', :'app_pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'freshflow_app') \gexec

SELECT 'CREATE ROLE freshflow_authresolver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'freshflow_authresolver') \gexec

GRANT freshflow_authresolver TO freshflow_owner;

-- Preserve the Step 10 read-only backup account; never use it for runtime writes.
\if :{?backup_pw}
SELECT format('CREATE ROLE freshflow_backup LOGIN BYPASSRLS PASSWORD %L', :'backup_pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'freshflow_backup') \gexec
GRANT pg_read_all_data TO freshflow_backup;
\endif

\if :{?database_name}
\else
  \set database_name freshflow
\endif

SELECT format('CREATE DATABASE %I OWNER freshflow_owner', :'database_name')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'database_name') \gexec

\c :database_name
GRANT USAGE ON SCHEMA public TO freshflow_app;
GRANT USAGE, CREATE ON SCHEMA public TO freshflow_authresolver;

\echo 'Bootstrap complete. Put these passwords into .env, then run the alembic upgrade.'
