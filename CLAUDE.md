> **Contexto global de CompuFinder** (arquitectura, contratos, glosario, ADRs, specs, agent teams y flujo de git):
> `../compufinder-workspace/CLAUDE.md`. Aquí solo va lo específico de este repo.

# CompuFinder Backend

Dueño del **esquema** `products_*` (migraciones Django) y de la **API** REST que consume el frontend por la red
interna (BFF). El scraper (`../pc-scraper-workspace`) escribe las tablas con SQL; hoy todavía lo hace el Airflow viejo
(`../CompuFinder_scraping`) hasta que el scraper nuevo cargue (ADR 0006).

## Dónde está cada cosa

| Archivo | Para qué | Cuándo leerlo |
| ------- | -------- | ------------- |
| `RETOMAR.md` | Foto del estado al cerrar la última sesión | Al empezar una sesión |
| `TASK.md` | Backlog con IDs (`BE-0xx`), estado, spec y "Done when" | Antes de empezar una tarea |
| `../compufinder-workspace/specs/backend/` | Specs de este repo (plantilla incluida) | Antes de implementar o testear |
| `../compufinder-workspace/docs/contrato-api.md` | **Contrato con el front:** filas B-01…B-86 con Estado y Nombre real | Antes de tocar un endpoint, filtro o campo |
| `../compufinder-workspace/docs/contrato-scraper.md` | Qué escribe el scraper en `products_*` | Antes de tocar el modelo |
| `docs/infraestructura.md` | VM, Docker, nginx, PostgreSQL, red y secretos (describe GCP: obsoleto, ver ADR 0011) | Antes de tocar deploy o seguridad |
| `.claude/rules/` | Reglas de código por tema (`django`, `api-contract`, `security`) | Se cargan solas |
| `.claude/agents/`, `.claude/skills/` | `backend-reviewer` y `/task BE-0xx` | — |

## Stack

- **Python 3.14** (`.python-version`; imagen `python:3.14-slim`), **Django 5.2 LTS**, **DRF 3.18**,
  `django-filter` 26, SimpleJWT 5.5, `django-environ`, PostgreSQL (`psycopg2-binary`), gunicorn, nginx, certbot.
- Settings por entorno: `settings/base.py`, `dev.py`, `prod.py`; `manage.py` usa `settings.dev`.
- Apps: `products` (catálogo: `Company`, `Brand`, `Category`, `Product`, `Price`, `Stock`, `ProductGroup`,
  `OfferClick`, `PriceStats`), `jwt_auth` (registro y tokens), `google_auth` (vacía).
- **Dependencias con uv:** rangos en `pyproject.toml`, versiones exactas en `uv.lock` (ambos en git). `uv sync` crea
  `.venv/`; `uv run …` lo usa. Python lo instala uv (`uv python install 3.14`), no el del sistema.
  - Agregar una librería: `uv add <paquete>` (dev: `uv add --dev`). Nunca `pip install`.
  - Subir versiones es una tarea propia: `uv lock --upgrade-package <paquete>` y revisar el diff de `uv.lock`.

⚠️ **El scraper escribe con SQL, sin el ORM:** toda columna nueva en `products_*` debe tener default en la base o ser
nullable (`.claude/rules/django.md`).

## Comandos

```bash
uv sync
uv run python manage.py check                              # validar proyecto
uv run python manage.py test                               # tests
uv run python manage.py makemigrations --check --dry-run   # ¿faltan migraciones?
uv run python manage.py showmigrations                     # estado de migraciones
uv run python manage.py runserver 127.0.0.1:8000           # API local (en WSL)
uv run python manage.py refrescar_estadisticas             # después de cargar datos
uv run python manage.py agrupar_productos --dry-run        # solo diagnóstico: agrupa el scraper (BE-072); sin --dry-run pisa sus grupos
docker compose up -d                                       # django_app + nginx (ver docs/infraestructura.md)
```

**Antes de dar una tarea por terminada:** `check`, `test` y `makemigrations --check --dry-run` sin errores, y la
fila B-xx del contrato actualizada.

## Variables de entorno

Lista en `.env.example` (`SECRET_KEY`, `DB_*`, `HOST`, `PORT`, `ALLOWED_HOSTS`,
`SERVER_NAME`, `DOMAIN`, `EMAIL`, …). **Nunca leer, imprimir ni commitear `.env`**, la clave de cuenta de servicio
de GCP (`scp-compufinder-*.json`) ni el estado de Terraform (`*.tfstate`, `*.tfvars`).

## Reglas de este repo

- **Migraciones:** Claude las genera y las revisa, pero **no ejecuta `migrate`** sin preguntar (toca la base).
- Montos `DecimalField` (también en serializers), fechas con zona; Lima solo para calcular "días".

## Git

Rama corta desde `main` y PR (ADR 0015). En agent teams el commit lo hace el lead con aprobación del dueño (ADR 0015,
ajuste 2026-12-17); en una sesión solo de este repo, Claude commitea con aprobación explícita del dueño. Siempre con
archivos explícitos y los IDs en el mensaje (`BE-031: …`); el push y el PR los hace el lead desde el repo meta.
