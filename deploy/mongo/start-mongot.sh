#!/bin/bash
# Start mongot. Its password must be in a file that only its user can read, without a new line.
set -euo pipefail

umask 277
rm -f /tmp/mongot-password
printf '%s' "${MONGO_SEARCH_PASSWORD:?}" >/tmp/mongot-password
umask 022
unset MONGO_SEARCH_PASSWORD

exec /mongot-on-prem/mongot --config /etc/mongot.yml --jvm-flags "-Xms256m -Xmx512m"
