#!/bin/bash
# Un backup: pg_dump formato custom -> $BACKUP_DIR/<db>-<UTC>.dump, verificado y con retención. BE-054.
# Credenciales solo por variables libpq (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE); nunca en el código.
# Con BACKUP_S3_URI (s3://bucket/prefijo) sube además a S3 el dump nuevo y los que sigan pendientes (BE-069, BE-077);
# las credenciales de AWS solo por las variables estándar (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
# AWS_DEFAULT_REGION). Un dump subido queda marcado con `<dump>.uploaded` (no se lista el bucket: solo PutObject).
#   backup.sh               dump nuevo, subida de pendientes y retención
#   backup.sh upload-only   solo sube los pendientes (lo usa loop.sh para reintentar)
# Salida: 0 ok; 4 = hay dumps sin subir; otro = no hay dump nuevo.
set -euo pipefail

: "${PGDATABASE:?definir PGDATABASE}" "${PGUSER:?definir PGUSER}" "${PGHOST:?definir PGHOST}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
case "$RETENTION_DAYS" in ''|*[!0-9]*) echo "BACKUP_RETENTION_DAYS inválido: $RETENTION_DAYS" >&2; exit 2;; esac
mode="${1:-}"
case "$mode" in ''|upload-only) ;; *) echo "uso: backup.sh [upload-only]" >&2; exit 2;; esac

mkdir -p "$BACKUP_DIR"
shopt -s nullglob

# Sube los dumps sin marca, del más nuevo al más viejo. Un fallo no corta los demás.
upload_pending() {
  [ -n "${BACKUP_S3_URI:-}" ] || return 0
  if [[ "$BACKUP_S3_URI" != s3://* ]]; then
    echo "[backup] ERROR: subida a S3 FALLÓ: BACKUP_S3_URI debe empezar con s3://. Dumps locales conservados." >&2
    return 4
  fi
  local dumps=("$BACKUP_DIR/${PGDATABASE}"-*.dump) status=0 i file dest
  for ((i = ${#dumps[@]} - 1; i >= 0; i--)); do
    file="${dumps[i]}"
    [ ! -e "$file.uploaded" ] || continue
    dest="${BACKUP_S3_URI%/}/$(basename "$file")"
    if aws s3 cp --only-show-errors "$file" "$dest"; then
      echo "$dest" > "$file.uploaded"
      echo "[backup] subido a S3: $dest"
    else
      echo "[backup] ERROR: subida a S3 FALLÓ ($dest). Dump local conservado: $file" >&2
      status=4
    fi
  done
  return "$status"
}

upload_status=0
if [ "$mode" = "upload-only" ]; then
  upload_pending || upload_status=$?
  exit "$upload_status"
fi

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
final="$BACKUP_DIR/${PGDATABASE}-${stamp}.dump"
tmp="$final.partial"
trap 'rm -f "$tmp"' EXIT

echo "[backup] pg_dump de ${PGDATABASE}@${PGHOST} -> $final"
pg_dump --format=custom --no-owner --file="$tmp"
# Un dump que pg_restore no puede listar no sirve: se descarta antes de renombrarlo.
pg_restore --list "$tmp" > /dev/null
rm -f "$final.uploaded"
mv "$tmp" "$final"
echo "[backup] ok ($(du -h "$final" | cut -f1))"

# Antes de la retención: un dump a punto de vencer tiene un último intento.
upload_pending || upload_status=$?

# Retención: borra dumps de más de N días (y su marca), pero nunca el más reciente (aunque sea viejo). También borra
# los que nunca llegaron a S3, con aviso: conservarlos sin límite llenaría el disco.
newest="$(ls -1 "$BACKUP_DIR"/"${PGDATABASE}"-*.dump | sort | tail -n 1)"
while IFS= read -r old; do
  if [ -n "${BACKUP_S3_URI:-}" ] && [ ! -e "$old.uploaded" ]; then
    echo "[backup] ERROR: retención: se borra SIN haber llegado a S3: $old" >&2
  fi
  rm -f "$old" "$old.uploaded"
  echo "[backup] retención: borrado $old"
done < <(find "$BACKUP_DIR" -maxdepth 1 -name "${PGDATABASE}-*.dump" -mtime "+$RETENTION_DAYS" ! -path "$newest")

# Marcas sin dump (borrado a mano).
for mark in "$BACKUP_DIR/${PGDATABASE}"-*.dump.uploaded; do
  [ -e "${mark%.uploaded}" ] || rm -f "$mark"
done

exit "$upload_status"
