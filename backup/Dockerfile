# Servicio de backups de PostgreSQL (BE-054). Mismo major que la base (postgres:16) para que pg_dump/pg_restore coincidan.
FROM postgres:16
# AWS CLI v2 (BE-069, subida de los dumps a S3), fijada a una versión: subirla es un cambio explícito.
COPY --from=amazon/aws-cli:2.44.6 /usr/local/aws-cli /usr/local/aws-cli
RUN ln -s /usr/local/aws-cli/v2/current/bin/aws /usr/local/bin/aws && aws --version
COPY backup.sh restore.sh restore-check.sh loop.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/restore.sh /usr/local/bin/restore-check.sh /usr/local/bin/loop.sh
ENV TZ=America/Lima BACKUP_DIR=/backups
# Se ejecuta como `postgres` (no root); /backups con ese dueño para que un volumen nuevo lo herede.
RUN mkdir -p /backups && chown postgres:postgres /backups
USER postgres
ENTRYPOINT ["/usr/local/bin/loop.sh"]
