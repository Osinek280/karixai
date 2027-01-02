#!/bin/sh
# Replaces the database with a backup. The present one is kept until the new one is complete.
set -eu
file="/backups/$(basename "${1:-}")"
if [ -z "${1:-}" ] || [ ! -f "$file" ]; then
    echo "Podaj nazwe pliku z folderu backups:"
    ls /backups | grep '\.dump$' || echo "(brak kopii)"
    exit 1
fi
sql() { psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 --dbname "$@"; }
if [ "$(sql postgres -tAc "SELECT count(*) FROM pg_stat_activity WHERE datname = '$PGDATABASE'")" != 0 ]; then
    echo "Najpierw zatrzymaj aplikacje: docker compose stop api worker"
    exit 1
fi
sql postgres -c "DROP DATABASE IF EXISTS karix_restored" -c "CREATE DATABASE karix_restored"
pg_restore --exit-on-error --single-transaction --no-owner --dbname karix_restored "$file"
# Mail sent after the backup was made is not in it. Nothing may be sent before the user looks.
sql karix_restored <<'SQL'
DO $$ BEGIN
    IF EXISTS (SELECT FROM information_schema.columns
               WHERE table_name = 'settings' AND column_name = 'paused') THEN
        UPDATE settings SET paused = true, pause_reason =
            'Przywrócono kopię bazy. Maile wysłane po jej utworzeniu mogą być w niej nieznane.';
        UPDATE messages SET state = 'uncertain' WHERE state = 'sending';
    END IF;
END $$;
SQL
sql postgres -c "DROP DATABASE IF EXISTS karix_previous"
sql postgres -c "ALTER DATABASE $PGDATABASE RENAME TO karix_previous"
sql postgres -c "ALTER DATABASE karix_restored RENAME TO $PGDATABASE"
echo "Baza przywrocona, wysylka jest wstrzymana. Uruchom aplikacje: docker compose up -d"
echo "Poprzednia baza czeka pod nazwa karix_previous do nastepnego przywracania."
