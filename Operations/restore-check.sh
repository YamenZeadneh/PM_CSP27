#!/bin/sh
# Run INSIDE backup container. Never restores over the source.
set -eu
umask 077
dump=${1:?Supply the dump path from /backups}
backup_dir=${BACKUP_DIR:-/backups}
case "$dump" in "$backup_dir"/cafequick-*.dump) ;; *) exit 2 ;; esac
target="cafequick_restore_$(date +%s)_$$"
createdb "$target"
trap 'dropdb --if-exists "$target"' EXIT HUP INT TERM
pg_restore --exit-on-error --no-owner --no-privileges --dbname="$target" "$dump"
psql -X --set ON_ERROR_STOP=1 --dbname="$target" <<'SQL'
SELECT count(*) AS users FROM "user";
SELECT count(*) AS orders FROM "order";
SELECT count(*) AS menu_items FROM menuitem;
SELECT count(*) AS wallets FROM wallet;
SELECT coalesce(sum(balance), 0) AS total_wallet_fils FROM wallet;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM wallet w LEFT JOIN wallettransaction t ON w.id=t.wallet_id
     GROUP BY w.id,w.balance HAVING w.balance <> coalesce(sum(t.amount),0))
     OR EXISTS (SELECT 1 FROM wallet WHERE balance < 0)
     OR EXISTS (SELECT 1 FROM menuitem WHERE stock < 0) THEN
    RAISE EXCEPTION 'Restored ledger/stock invariant failed';
  END IF;
END $$;
SQL
echo "Restore drill passed; disposable restore database removed on exit."
