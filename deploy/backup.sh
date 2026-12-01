#!/bin/sh
# Nightly backup: database + uploaded files, kept for 14 days. Run from the folder with docker-compose.yml.
# Example cron line (02:30 every night):  30 2 * * * cd /opt/pledgepoint && ./deploy/backup.sh >> backup.log 2>&1
set -e
DEST="${BACKUP_DIR:-./backups}"
STAMP="$(date +%Y-%m-%d_%H%M)"
mkdir -p "$DEST"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$DEST/db_$STAMP.dump"
docker compose exec -T web tar -C /data -czf - media > "$DEST/media_$STAMP.tar.gz"
find "$DEST" -type f -mtime +14 -delete
echo "Backup written: $DEST/db_$STAMP.dump and media_$STAMP.tar.gz"
# Copy $DEST somewhere else too (another server, or cloud storage). A backup on the same machine
# doesn't survive that machine failing.
