#!/bin/sh
# Runs once, when the PostgreSQL volume is empty. The application signs in as careevidence_app,
# which owns no table and cannot bypass row-level security (ADR-010). Migrations use the
# administrator, through CAREEVIDENCE_MIGRATION_DATABASE_URL. The outbox dispatcher signs in as
# careevidence_dispatcher, which cannot read any document (ADR-027).
set -eu
: "${POSTGRES_APP_PASSWORD:?}" "${POSTGRES_DISPATCHER_PASSWORD:?}"
psql -v ON_ERROR_STOP=1 -v password="$POSTGRES_APP_PASSWORD" \
  -v dispatcher_password="$POSTGRES_DISPATCHER_PASSWORD" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE ROLE careevidence_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'password';
CREATE ROLE careevidence_dispatcher LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'dispatcher_password';
SQL
