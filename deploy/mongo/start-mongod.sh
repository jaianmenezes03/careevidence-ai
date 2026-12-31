#!/bin/bash
# Start mongod as a replica set of one member, with access control (ADR-021).
set -euo pipefail

# The key file is the password between members. This set has one, so a new key at each start is
# enough, and no secret stays in the repository or in a volume.
umask 277
rm -f /tmp/keyfile
head -c 512 /dev/urandom | base64 -w 0 >/tmp/keyfile
umask 077

exec mongod \
  --dbpath /data/db \
  --bind_ip_all \
  --replSet rs0 \
  --keyFile /tmp/keyfile \
  --wiredTigerCacheSizeGB 0.25 \
  --setParameter searchIndexManagementHostAndPort=mongot:27028 \
  --setParameter mongotHost=mongot:27028 \
  --setParameter skipAuthenticationToSearchIndexManagementServer=false \
  --setParameter useGrpcForSearch=true
