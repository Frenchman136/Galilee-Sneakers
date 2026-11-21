#!/usr/bin/env bash
# Daily backup of the database and the photos. Keeps 14 days on this server.
# If you set up "rclone" (see DEPLOY.md, step 12) it also copies each backup OFF the server.
set -euo pipefail

APP=/srv/galilee/app
BACKUPS=/srv/galilee/backups
STAMP=$(date +%Y-%m-%d_%H%M)
mkdir -p "$BACKUPS"

DB_URL=$(grep '^DATABASE_URL=' "$APP/.env" | cut -d= -f2-)
MEDIA=$(grep '^MEDIA_ROOT=' "$APP/.env" | cut -d= -f2- || true)
MEDIA=${MEDIA:-/srv/galilee/media}

pg_dump "$DB_URL" | gzip > "$BACKUPS/db_$STAMP.sql.gz"
tar -czf "$BACKUPS/photos_$STAMP.tar.gz" -C "$(dirname "$MEDIA")" "$(basename "$MEDIA")"

# Delete backups older than 14 days
find "$BACKUPS" -type f -mtime +14 -delete

# Copy off the server if rclone has a remote called "backup" (Google Drive, Dropbox, ...)
if command -v rclone >/dev/null 2>&1 && rclone listremotes | grep -q '^backup:'; then
    rclone copy "$BACKUPS" backup:galilee-backups --max-age 2d
fi
echo "Backup finished: $STAMP"
