#!/bin/bash
# Restaura un dump en la base indicada. BE-054.
#   restore.sh <archivo.dump> <base_destino>
# Si la base destino es PGDATABASE (la base real) exige CONFIRM_OVERWRITE=yes: pisa las tablas existentes.
set -euo pipefail

dump="${1:?uso: restore.sh <archivo.dump> <base_destino>}"
target="${2:?uso: restore.sh <archivo.dump> <base_destino>}"
[ -f "$dump" ] || { echo "no existe $dump" >&2; exit 2; }

if [ "$target" = "${PGDATABASE:-}" ] && [ "${CONFIRM_OVERWRITE:-}" != "yes" ]; then
  echo "Destino = base real ($target). Para pisarla: CONFIRM_OVERWRITE=yes. Para probar usa restore-check.sh." >&2
  exit 3
fi

if ! psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$target'" | grep -q 1; then
  createdb "$target"
fi
echo "[restore] $dump -> $target"
pg_restore --dbname="$target" --no-owner --clean --if-exists --exit-on-error "$dump"
echo "[restore] ok"
