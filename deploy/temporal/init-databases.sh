#!/bin/sh
# Runs once, when the Temporal PostgreSQL volume is empty. The server role owns its two
# databases and is not a superuser. Nobody else may connect to them.
set -eu
: "${TEMPORAL_DB_PASSWORD:?}"
psql -v ON_ERROR_STOP=1 -v password="$TEMPORAL_DB_PASSWORD" -U "$POSTGRES_USER" -d postgres <<'SQL'
CREATE ROLE temporal LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'password';
CREATE DATABASE temporal OWNER temporal;
CREATE DATABASE temporal_visibility OWNER temporal;
REVOKE CONNECT ON DATABASE postgres, temporal, temporal_visibility FROM PUBLIC;
SQL
