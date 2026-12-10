#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
exec docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml "$@"
