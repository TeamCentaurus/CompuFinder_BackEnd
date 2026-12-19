#!/bin/bash
# Un backup: pg_dump formato custom -> $BACKUP_DIR/<db>-<UTC>.dump, verificado y con retención. BE-054.
# Credenciales solo por variables libpq (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE); nunca en el código.
set -euo pipefail

: "${PGDATABASE:?definir PGDATABASE}" "${PGUSER:?definir PGUSER}" "${PGHOST:?definir PGHOST}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
case "$RETENTION_DAYS" in ''|*[!0-9]*) echo "BACKUP_RETENTION_DAYS inválido: $RETENTION_DAYS" >&2; exit 2;; esac

mkdir -p "$BACKUP_DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
final="$BACKUP_DIR/${PGDATABASE}-${stamp}.dump"
tmp="$final.partial"
trap 'rm -f "$tmp"' EXIT

echo "[backup] pg_dump de ${PGDATABASE}@${PGHOST} -> $final"
pg_dump --format=custom --no-owner --file="$tmp"
# Un dump que pg_restore no puede listar no sirve: se descarta antes de renombrarlo.
pg_restore --list "$tmp" > /dev/null
mv "$tmp" "$final"
echo "[backup] ok ($(du -h "$final" | cut -f1))"

# Retención: borra dumps de más de N días, pero nunca el más reciente (aunque sea viejo).
newest="$(ls -1 "$BACKUP_DIR"/"${PGDATABASE}"-*.dump | sort | tail -n 1)"
find "$BACKUP_DIR" -maxdepth 1 -name "${PGDATABASE}-*.dump" -mtime "+$RETENTION_DAYS" ! -path "$newest" -print -delete \
  | sed 's/^/[backup] retención: borrado /'
