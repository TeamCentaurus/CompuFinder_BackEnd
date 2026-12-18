#!/bin/sh
set -e

# Las migraciones se generan en desarrollo y se commitean; aquí nunca `makemigrations` (security.md).
# `migrate` es un paso explícito del deploy (BE-002/BE-050); solo corre aquí con RUN_MIGRATIONS=1 (primera vez en local).
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    echo "Ejecutando migrate..."
    python manage.py migrate --noinput
fi

# Recoger archivos estáticos (volumen compartido con nginx)
echo "Ejecutando collectstatic..."
python manage.py collectstatic --noinput

# Iniciar el servidor Django con Gunicorn (bind y workers en config/gunicorn/conf.py)
echo "Iniciando el servidor Django con Gunicorn..."
exec gunicorn -c config/gunicorn/conf.py myproject.wsgi:application
