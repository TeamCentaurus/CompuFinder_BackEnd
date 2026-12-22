#!/bin/bash
# Programa un backup diario a BACKUP_TIME (HH:MM, hora de $TZ = America/Lima). BE-054.
# Sin cron: un bucle que duerme hasta la próxima hora. `run-now` hace un backup y sale.
set -uo pipefail

if [ "${1:-}" = "run-now" ]; then exec backup.sh; fi
if [ "${1:-}" != "" ]; then exec "$@"; fi   # permite `docker compose run backup restore-check.sh`

# Falla fuerte al arrancar si /backups no es escribible (volumen creado root:root, etc.).
BACKUP_DIR="${BACKUP_DIR:-/backups}"
if ! mkdir -p "$BACKUP_DIR" 2>/dev/null || ! touch "$BACKUP_DIR/.escritura" 2>/dev/null; then
  echo "[loop] ERROR: $BACKUP_DIR no es escribible por $(id -un); los backups fallarían. Revisar el dueño del volumen." >&2
  exit 1
fi
rm -f "$BACKUP_DIR/.escritura"

BACKUP_TIME="${BACKUP_TIME:-03:30}"
[[ "$BACKUP_TIME" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || { echo "BACKUP_TIME inválido: $BACKUP_TIME" >&2; exit 2; }

# Reintentos de la subida a S3 el mismo día (BE-077): espera inicial que se duplica; por defecto 5, 10, 20 y 40 min.
RETRIES="${BACKUP_UPLOAD_RETRIES:-4}"
RETRY_WAIT="${BACKUP_UPLOAD_RETRY_WAIT:-300}"
[[ "$RETRIES" =~ ^[0-9]+$ && "$RETRY_WAIT" =~ ^[1-9][0-9]*$ ]] || { echo "BACKUP_UPLOAD_RETRIES o BACKUP_UPLOAD_RETRY_WAIT inválido" >&2; exit 2; }

# Instante (epoch) del próximo backup programado.
proximo_backup() {
  local t
  t="$(date -d "today $BACKUP_TIME" +%s)"
  [ "$t" -gt "$(date +%s)" ] || t="$(date -d "tomorrow $BACKUP_TIME" +%s)"
  echo "$t"
}

# Solo sube pendientes (sin otro pg_dump). Una espera que alcance el backup siguiente no se hace: ese los sube.
reintentar_subida() {
  local limite wait="$RETRY_WAIT" i
  limite="$(proximo_backup)"
  for ((i = 1; i <= RETRIES; i++)); do
    [ "$(($(date +%s) + wait))" -lt "$limite" ] || break
    echo "[loop] reintento $i/$RETRIES de la subida en $wait s"
    sleep "$wait"
    if backup.sh upload-only; then return 0; fi
    wait=$((wait * 2))
  done
  echo "[loop] quedan dumps sin subir a S3; se reintentan con el próximo backup" >&2
}

while true; do
  now="$(date +%s)"
  next="$(proximo_backup)"
  echo "[loop] próximo backup: $(date -d "@$next" '+%F %T %Z') (en $((next - now)) s)"
  sleep "$((next - now))"
  status=0
  backup.sh || status=$?
  [ "$status" -eq 0 ] || echo "[loop] backup FALLÓ (código $status)" >&2
  [ "$status" -ne 4 ] || reintentar_subida
done
