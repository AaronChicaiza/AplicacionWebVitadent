#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
destination=/var/backups/vitadent
mkdir -p "$destination"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
sh deploy/compose.sh exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl -Fc' > "$destination/$stamp-postgres.dump.tmp"
mv "$destination/$stamp-postgres.dump.tmp" "$destination/$stamp-postgres.dump"
sh deploy/compose.sh exec -T web tar -czf - -C /app/media . > "$destination/$stamp-media.tar.gz.tmp"
mv "$destination/$stamp-media.tar.gz.tmp" "$destination/$stamp-media.tar.gz"
echo "Respaldo completado: $stamp"
