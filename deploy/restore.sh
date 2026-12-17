#!/usr/bin/env bash
# Stellt eine Sicherung wieder her: ./deploy/restore.sh /mnt/backup/crestron-2026-12-16_0230.dump
# Achtung: ersetzt den aktuellen Datenbestand vollstaendig.
set -euo pipefail
cd "$(dirname "$0")/.."
file="${1:?Pfad zur .dump-Datei angeben}"
read -r -p "Datenbank mit $file ueberschreiben? (ja/nein) " ok
[ "$ok" = "ja" ] || exit 1
docker compose stop app
docker compose exec -T db pg_restore -U crestron -d crestron --clean --if-exists < "$file"
docker compose start app
echo "Wiederhergestellt aus $file"
