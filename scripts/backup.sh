#!/bin/sh
# Saves the whole database to ./backups. Run with: docker compose run --rm backup
set -eu
name="karix-$(date +%Y-%m-%d-%H%M%S).dump"
pg_dump --format=custom --file="/backups/$name.part" "$PGDATABASE"
mv "/backups/$name.part" "/backups/$name"
echo "Kopia zapisana: backups/$name"
