#!/bin/sh
set -eu
umask 077
backup_dir=${BACKUP_DIR:-/backups}
mkdir -p "$backup_dir"

backup() (
    tmp=$(mktemp "$backup_dir/.cafequick-XXXXXX") || exit 1
    target="$backup_dir/cafequick-$(date +%Y%m%d-%H%M%S)-${tmp##*-}.dump"
    encrypted=
    trap 'rm -f "$tmp"; if [ -n "$encrypted" ]; then rm -f "$encrypted"; fi' EXIT
    trap 'exit 1' HUP INT TERM
    pg_dump --format=custom --no-owner --no-privileges --file="$tmp" || exit 1
    pg_restore --list "$tmp" >/dev/null || exit 1
    mv "$tmp" "$target" || exit 1
    if [ -n "${BACKUP_ARCHIVE_DIR:-}" ] || [ -n "${BACKUP_RECIPIENT_CERT:-}" ]; then
        : "${BACKUP_ARCHIVE_DIR:?Missing archive directory}" "${BACKUP_RECIPIENT_CERT:?Missing public certificate}"
        encrypted=$(mktemp "$BACKUP_ARCHIVE_DIR/.cafequick-XXXXXX") || exit 1
        openssl cms -encrypt -binary -aes-256-gcm -outform DER -in "$target" \
            -out "$encrypted" "$BACKUP_RECIPIENT_CERT" || exit 1
        mv "$encrypted" "$BACKUP_ARCHIVE_DIR/${target##*/}.cms" || exit 1
        echo "Encrypted archive written: ${target##*/}.cms"
    fi
    echo "Backup verified as readable: ${target##*/}"
    find "$backup_dir" -type f -name 'cafequick-*.dump' -mtime "+${BACKUP_RETENTION_DAYS:-14}" -delete || exit 1
)
if [ "${1:-}" = "--once" ]; then backup; exit; fi
# The container uses Asia/Amman; weekday numbers follow the Python convention.
last=""
while true; do
    hour=$(date +%H)
    day=$(date +%u); day=$((day - 1))
    stamp=$(date +%Y%m%d-%H)
    if [ "$hour" -ge 8 ] && [ "$hour" -le 15 ]; then
        case ",${CAFEQUICK_WORKING_DAYS:-0,1,2,3,6}," in
            *",$day,"*)
                if [ "$stamp" != "$last" ]; then
                    if backup; then last="$stamp"; else echo "BACKUP FAILED" >&2; fi
                fi ;;
        esac
    fi
    sleep 30
done
