#!/bin/bash
# Prueba de restore sin tocar la base real: restaura en una base temporal, cuenta filas y la borra. BE-054.
#   restore-check.sh [archivo.dump]     (por defecto, el más reciente de $BACKUP_DIR)
# Requiere permiso CREATEDB (el usuario de la base lo tiene).
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/backups}"
dump="${1:-$(ls -1 "$BACKUP_DIR"/*.dump 2>/dev/null | sort | tail -n 1)}"
[ -n "$dump" ] && [ -f "$dump" ] || { echo "no hay dumps en $BACKUP_DIR" >&2; exit 2; }
scratch="${RESTORE_CHECK_DB:-cf_restore_check}"
[ "$scratch" != "${PGDATABASE:-}" ] || { echo "la base temporal no puede ser la real" >&2; exit 2; }

trap 'dropdb --if-exists "$scratch" >/dev/null 2>&1 || true' EXIT
dropdb --if-exists "$scratch"
createdb "$scratch"
echo "[restore-check] $dump -> $scratch"
pg_restore --dbname="$scratch" --no-owner --exit-on-error "$dump"

tables="$(psql -d "$scratch" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")"
echo "[restore-check] tablas public: $tables"
[ "$tables" -gt 0 ] || { echo "[restore-check] FALLÓ: base vacía" >&2; exit 1; }
# Filas por tabla de products_* (conteo exacto), para comparar con la base real.
psql -d "$scratch" -Atc "SELECT relname FROM pg_class WHERE relkind='r' AND relname LIKE 'products\_%' ORDER BY 1" |
while read -r t; do
  echo "[restore-check] $t: $(psql -d "$scratch" -Atc "SELECT count(*) FROM \"$t\"")"
done
echo "[restore-check] ok"
