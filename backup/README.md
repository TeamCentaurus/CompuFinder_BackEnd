# Backups de PostgreSQL (BE-054)

`pg_dump` diario (formato custom) del servicio `backup`, con retención y restore probado con datos (BE-076; los dumps de una base sin la migración `products.0014`
fallan al crear el índice de búsqueda). Sin credenciales en el
código: usa `DB_NAME`, `DB_USER`, `DB_PASSWORD` del `.env` del compose (se pasan como variables libpq).

| Archivo | Qué hace |
| ------- | -------- |
| `loop.sh` | Entry point: duerme hasta `BACKUP_TIME` (hora de Lima, default `03:30`) y corre `backup.sh` cada día |
| `backup.sh` | `pg_dump -Fc` a `/backups/<db>-<UTC>.dump`; lo valida con `pg_restore --list`; borra dumps de más de `BACKUP_RETENTION_DAYS` (default 7), nunca el más reciente; con `BACKUP_S3_URI` sube el dump a S3 |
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

## Copia fuera del servidor (S3, BE-069)

| Variable | Valor |
| -------- | ----- |
| `BACKUP_S3_URI` | `s3://compufinder-backups-<entorno>/` (se admite un prefijo). Vacía o ausente: no se sube nada |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | usuario IAM **solo con `s3:PutObject`** en ese bucket (Lightsail no tiene roles de instancia) |
| `AWS_DEFAULT_REGION` | región del bucket |

- Las credenciales llegan solo por variables de entorno (el `.env` del compose, permisos 600).
- El servicio `backup` necesita salida a internet: si solo está en una red `internal`, la subida falla.
- La CLI de AWS va en la imagen con versión fijada (`Dockerfile`).
- Se sube después de validar el dump. El nombre del objeto es el del archivo local.
- Cada dump subido queda marcado con `<dump>.uploaded` en `/backups` (no se lista el bucket: el usuario solo tiene
  `PutObject`). Al activar S3 por primera vez se suben también los dumps que ya existían.

**Si la subida falla** (BE-077): `[backup] ERROR: subida a S3 FALLÓ …` en el log, código de salida **4** mientras quede
algo pendiente, y el dump local se conserva. Un fallo no corta los demás.

- El mismo día, el bucle reintenta solo la subida (sin otro `pg_dump`): `BACKUP_UPLOAD_RETRIES` veces (default 4; 0 lo
  desactiva), empezando a los `BACKUP_UPLOAD_RETRY_WAIT` segundos (default 300) y duplicando: 5, 10, 20 y 40 min. No
  reintenta si la espera alcanza el backup siguiente.
- Cada corrida siguiente vuelve a intentar todos los pendientes, del más nuevo al más viejo.
- A mano: `$C run --rm backup backup.sh upload-only`.

**Retención de un pendiente:** manda la retención. Un dump que supera `BACKUP_RETENTION_DAYS` tiene un último intento de
subida y, si falla, se borra igual con `[backup] ERROR: retención: se borra SIN haber llegado a S3`. Así el disco no
crece más con S3 caído que sin S3; a cambio, una caída de S3 más larga que la retención pierde la copia externa de los
días más viejos. El más reciente nunca se borra.

- La retención en S3 es el ciclo de vida del bucket (30 días), no la de este script.

### Restaurar desde S3 (prueba antes de abrir la beta, E6)

El usuario del servidor no puede leer el bucket. Descargar el dump con otras credenciales (consola de S3 o el usuario de
trabajo), copiarlo al volumen `pgbackups` o a un PostgreSQL desechable y correr
`restore-check.sh /backups/<archivo>.dump`.

## Restore real (base perdida o corrupta)

1. Parar quien escribe: `docker compose stop scraper django django-internal`.
2. Elegir el dump (`ls /backups`) y restaurar sobre la base real:
   `$C run --rm -e CONFIRM_OVERWRITE=yes backup restore.sh /backups/<db>-<fecha>.dump <DB_NAME>`
   (si la base no existe, se crea; con `--clean --if-exists` pisa las tablas del dump).
3. Verificar (`restore-check.sh` ya muestra los conteos por tabla), levantar los servicios y correr
   `refrescar_estadisticas` si el dump es anterior al último cierre de corrida (los grupos vienen en el dump; no
   correr `agrupar_productos`, que pisa los del scraper).
4. **No** correr `migrate` antes de restaurar: el dump ya trae el esquema y `django_migrations`.

## Límites conocidos

- Sin `BACKUP_S3_URI`, los dumps viven en el mismo host que la base: protegen contra un error lógico o una tabla
  borrada, **no** contra la pérdida del servidor.
- Si la subida falla más días que la retención, los dumps más viejos se borran sin haber llegado a S3.
- Si el contenedor está apagado a la hora programada, ese día no hay backup (el bucle no recupera corridas perdidas).
- Un fallo de backup o de subida solo queda en los logs (`docker compose logs backup`); no hay alerta.
