#!/bin/sh
set -eu
umask 077
mkdir -p /backups
backup() {
    target="/backups/cafequick-$(date +%Y%m%d-%H%M%S).dump"
    tmp="$target.partial"
    trap 'rm -f "$tmp"' EXIT HUP INT TERM
    pg_dump --format=custom --no-owner --no-privileges --file="$tmp"
    pg_restore --list "$tmp" >/dev/null
    mv "$tmp" "$target"
    trap - EXIT HUP INT TERM
    echo "Backup verified as readable: $(basename "$target")"
    find /backups -type f -name 'cafequick-*.dump' -mtime "+${BACKUP_RETENTION_DAYS:-14}" -delete
}
if [ "${1:-}" = "--once" ]; then backup; exit; fi
# UTC+03:00 Asia/Amman container TZ. Python weekday convention 0=Monday.
last=""
while true; do
    hour=$(date +%H)
    day=$(date +%u); day=$((day - 1))
    stamp=$(date +%Y%m%d-%H)
    if [ "$hour" -ge 8 ] && [ "$hour" -le 15 ]; then
        case ",${CAFEQUICK_WORKING_DAYS:-0,1,2,3,6}," in
            *",$day,"*)
                if [ "$stamp" != "$last" ]; then
                    if (backup); then last="$stamp"; else echo "BACKUP FAILED" >&2; fi
                fi ;;
        esac
    fi
    sleep 30
done
