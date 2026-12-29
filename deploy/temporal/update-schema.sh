#!/bin/sh
# Creates or upgrades the Temporal schemas. Safe to run on every start.
set -eu
for target in temporal:temporal temporal_visibility:visibility; do
  database=${target%%:*}
  folder=/etc/temporal/schema/postgresql/v12/${target##*:}/versioned
  temporal-sql-tool --db "$database" setup-schema -v 0.0
  temporal-sql-tool --db "$database" update-schema -d "$folder"
done
