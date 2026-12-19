# Servicio de backups de PostgreSQL (BE-054). Mismo major que la base (postgres:16) para que pg_dump/pg_restore coincidan.
FROM postgres:16
COPY backup.sh restore.sh restore-check.sh loop.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/restore.sh /usr/local/bin/restore-check.sh /usr/local/bin/loop.sh
ENV TZ=America/Lima BACKUP_DIR=/backups
# Se ejecuta como `postgres` (no root); /backups con ese dueño para que un volumen nuevo lo herede.
RUN mkdir -p /backups && chown postgres:postgres /backups
USER postgres
ENTRYPOINT ["/usr/local/bin/loop.sh"]
