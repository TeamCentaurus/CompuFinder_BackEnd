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

while true; do
  now="$(date +%s)"
  next="$(date -d "today $BACKUP_TIME" +%s)"
  [ "$next" -gt "$now" ] || next="$(date -d "tomorrow $BACKUP_TIME" +%s)"
  echo "[loop] próximo backup: $(date -d "@$next" '+%F %T %Z') (en $((next - now)) s)"
  sleep "$((next - now))"
  backup.sh || echo "[loop] backup FALLÓ (código $?); se reintenta mañana" >&2
done
