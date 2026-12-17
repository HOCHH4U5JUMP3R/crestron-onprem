#!/usr/bin/env bash
# Richtet die taegliche Sicherung um 02:30 per Cron ein (als Benutzer, der Docker nutzen darf).
set -euo pipefail
dir="$(cd "$(dirname "$0")/.." && pwd)"
chmod +x "$dir/deploy/backup.sh" "$dir/deploy/restore.sh"
line="30 2 * * * $dir/deploy/backup.sh >> $dir/backup.log 2>&1"
( crontab -l 2>/dev/null | grep -v 'deploy/backup.sh' ; echo "$line" ) | crontab -
echo "Eingerichtet: $line"
echo "Test jetzt: $dir/deploy/backup.sh"
