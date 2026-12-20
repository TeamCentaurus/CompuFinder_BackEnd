# Backups de PostgreSQL (BE-054)

`pg_dump` diario (formato custom) del servicio `backup`, con retención y restore probado. Sin credenciales en el
código: usa `DB_NAME`, `DB_USER`, `DB_PASSWORD` del `.env` del compose (se pasan como variables libpq).

| Archivo | Qué hace |
| ------- | -------- |
| `loop.sh` | Entry point: duerme hasta `BACKUP_TIME` (hora de Lima, default `03:30`) y corre `backup.sh` cada día |
| `backup.sh` | `pg_dump -Fc` a `/backups/<db>-<UTC>.dump`; lo valida con `pg_restore --list`; borra dumps de más de `BACKUP_RETENTION_DAYS` (default 7), nunca el más reciente |
| `restore-check.sh` | Prueba de restore **sin tocar la base real**: restaura el último dump en `cf_restore_check`, cuenta filas de `products_*` y la borra |
| `restore.sh` | Restaura un dump en una base destino; si es la base real exige `CONFIRM_OVERWRITE=yes` |
| (compose) | El servicio `backup` y el volumen `pgbackups` viven en `compufinder-workspace/deploy/docker-compose.yml` (red `internal`, sin puertos) |

## Operación (desde `compufinder-workspace/deploy`)

```bash
C="docker compose"
$C up -d --build backup
$C run --rm backup run-now            # backup inmediato
$C run --rm backup restore-check.sh   # probar el último dump (recomendado: mensual y tras cada cambio de esquema)
$C run --rm backup bash -c 'ls -lh /backups'
```

## Restore real (base perdida o corrupta)

1. Parar quien escribe: `docker compose stop scraper django django-internal`.
2. Elegir el dump (`ls /backups`) y restaurar sobre la base real:
   `$C run --rm -e CONFIRM_OVERWRITE=yes backup restore.sh /backups/<db>-<fecha>.dump <DB_NAME>`
   (si la base no existe, se crea; con `--clean --if-exists` pisa las tablas del dump).
3. Verificar (`restore-check.sh` ya muestra los conteos por tabla), levantar los servicios y correr
   `refrescar_estadisticas` + `agrupar_productos` si el dump es anterior al último cierre de corrida.
4. **No** correr `migrate` antes de restaurar: el dump ya trae el esquema y `django_migrations`.

## Límites conocidos

- Los dumps viven en un volumen del mismo host que la base: protegen contra un error lógico o una tabla borrada, **no**
  contra la pérdida de la VM. Falta copiarlos fuera del host (bucket u otra máquina): decisión del dueño (ADR 0011).
- Si el contenedor está apagado a la hora programada, ese día no hay backup (el bucle no recupera corridas perdidas).
- Un fallo de backup solo queda en los logs (`docker compose logs backup`); no hay alerta.
