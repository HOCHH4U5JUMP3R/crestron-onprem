#!/usr/bin/env bash
# Taegliche Sicherung der Datenbank. Aufruf aus dem Projektordner oder per Cron (siehe install-backup.sh).
# BACKUP_DIR und BACKUP_KEEP_DAYS kommen aus .env (Standard: /mnt/backup, 14 Tage).
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && . ./.env; set +a
BACKUP_DIR="${BACKUP_DIR:-/mnt/backup}"
KEEP="${BACKUP_KEEP_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/crestron-$(date +%F_%H%M).dump"
docker compose exec -T db pg_dump -U crestron -d crestron -Fc > "$file.tmp"
mv "$file.tmp" "$file"
# .env enthaelt alle Schluessel; ohne sie ist eine Wiederherstellung nur halb so viel wert
cp .env "$BACKUP_DIR/env-$(date +%F).bak" && chmod 600 "$BACKUP_DIR/env-$(date +%F).bak"
find "$BACKUP_DIR" -maxdepth 1 \( -name 'crestron-*.dump' -o -name 'env-*.bak' \) -mtime "+$KEEP" -delete
echo "$(date '+%F %T') Sicherung ok: $file ($(du -h "$file" | cut -f1))"
