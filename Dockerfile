FROM python:3.14-slim

# uv fijado a una versión: subirlo es un cambio explícito
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /Back_End_app

# Primero solo las dependencias (capa cacheada mientras no cambie uv.lock)
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

# Código de la app (lo excluido está en .dockerignore: secretos, venvs, docs)
COPY . /Back_End_app

# El venv del proyecto primero en el PATH: `python`, `gunicorn` salen de .venv
ENV PATH="/Back_End_app/.venv/bin:$PATH"

# Copia el script al contenedor y le da permisos de ejecución
COPY start-django.sh /usr/local/bin/start-django.sh
RUN chmod +x /usr/local/bin/start-django.sh

# Usuario sin privilegios (UID fijo para poder alinear permisos de volúmenes). Solo es dueño de lo que escribe:
# el destino de collectstatic (STATIC_ROOT = /var/www/html/static, volumen `staticfiles` del compose común). Un volumen
# nombrado nuevo hereda dueño y permisos de este directorio de la imagen; el código queda de root, solo lectura.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /var/www/html/static \
    && chown app:app /var/www/html/static
USER app

# Arranque por defecto; `docker compose run --rm django python manage.py …` lo reemplaza para los comandos de gestión
CMD ["start-django.sh"]
