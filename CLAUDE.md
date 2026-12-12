# CompuFinder Backend

API de CompuFinder, comparador público de precios de cómputo en Perú. **Airflow** (`../CompuFinder_scraping`)
scrapea tiendas a diario y escribe **directo en las tablas de Django** (`products_*`) → **este repo (Django + DRF)**
expone la API → el **frontend Next.js** (`../CompuFinder_FrontEnd`) la consume desde su servidor (patrón BFF).
El catálogo es público; login y reseñas son post-MVP.

## Dónde está cada cosa

| Archivo | Para qué | Cuándo leerlo |
| ------- | -------- | ------------- |
| `RETOMAR.md` | Foto del estado al cerrar la última sesión: qué quedó sin commitear y qué sigue | Al empezar una sesión |
| `TASK.md` | Backlog con IDs (`BE-0xx`), estado, spec y criterio "Done when" | Siempre, antes de empezar una tarea |
| `specs/` | Specs por feature: contrato, reglas, escenarios verificables (`_plantilla.md`) | Antes de implementar o testear |
| `../CompuFinder_FrontEnd/docs/backend-requirements.md` | **Contrato con el front:** filas B-01…B-86 con Estado y Nombre real | Antes de tocar un endpoint, filtro o campo |
| `../CompuFinder_FrontEnd/docs/frontend-architecture.md` | Por qué el front pide lo que pide (BFF, caché, webhook, `/ir/[offerId]`) | Si una fila B-xx no se entiende |
| `docs/infraestructura.md` | VM, Docker, nginx, PostgreSQL, Terraform, red y secretos: estado actual y objetivo | Antes de tocar deploy, red, settings o seguridad |
| `.claude/rules/` | Reglas de código por tema | Se cargan solas |
| `.claude/agents/`, `.claude/skills/` | Subagentes (`implementer`, `reviewer`) y `/task BE-0xx` | — |

## Spec-driven development (misma metodología que el front)

- **No se implementa una feature sin una spec `aprobada` en `specs/`.** Cada tarea de `TASK.md` dice qué spec cubre.
  Las tareas sin comportamiento (tooling, docs, limpieza) no necesitan spec.
- **La IA redacta, el dueño aprueba.** Claude escribe el borrador desde el contrato B-xx y el código, marca con `❓`
  lo que no está decidido (con una recomendación) y nunca inventa reglas. Solo el dueño cambia el estado a `aprobada`.
- **Los tests salen de la spec, no del código:** cada escenario (`E*`) y caso borde (`B*`) tiene un test que cita su ID.
- Si al implementar aparece un caso no cubierto: se detiene, se agrega como `❓` a la spec y se pregunta.
- Orden de verdad: **contrato B-xx del front > spec > código.** Si el backend no puede cumplir una fila tal cual,
  se anota en la spec como `❓` y se actualiza la fila (Estado / Nombre real) al cerrar.

## Stack

- **Python 3.14** (`.python-version`; imagen `python:3.14-slim`), **Django 5.2 LTS**, **DRF 3.18**,
  `django-filter` 26, SimpleJWT 5.5, `django-environ`, PostgreSQL (`psycopg2-binary`), gunicorn, nginx, certbot.
- Settings por entorno: `settings/base.py`, `dev.py`, `prod.py`; `manage.py` usa `settings.dev`.
- Apps: `products` (catálogo: `Company`, `Brand`, `Category`, `Product`, `Price`, `Stock`), `jwt_auth` (registro y
  tokens), `google_auth` (vacía).
- **Dependencias con uv:** rangos en `pyproject.toml`, versiones exactas en `uv.lock` (ambos en git). No hay
  `requirements.txt`. `uv sync` crea/actualiza `.venv/` (ignorado por git) y `uv run …` lo usa: no hace falta
  activarlo. Python lo instala uv (`uv python install 3.14`), **no** el del sistema (Ubuntu sigue con su 3.12).
  - Agregar una librería: `uv add <paquete>` (de desarrollo: `uv add --dev <paquete>`). Nunca `pip install`.
  - Subir versiones es una tarea propia, nunca mezclada con una feature: `uv lock --upgrade-package <paquete>` y
    revisar el diff de `uv.lock`.

⚠️ **Las tablas las escribe Airflow con SQL crudo** (`INSERT` con solo las columnas que conoce). Toda columna nueva
en `products_*` debe tener default en la base de datos o ser nullable, o se rompe el scrape. Ver
`.claude/rules/django.md`.

## Comandos

```bash
uv run python manage.py check                              # validar proyecto
uv run python manage.py test                               # tests
uv run python manage.py makemigrations --check --dry-run   # ¿faltan migraciones?
uv run python manage.py showmigrations                     # estado de migraciones
docker compose up -d                                        # django_app + nginx (ver docs/infraestructura.md)
```

**Antes de dar una tarea por terminada:** `check`, `test` y `makemigrations --check --dry-run` sin errores, y la
fila B-xx del contrato actualizada.

## Variables de entorno

Lista en `.env.example` (`SECRET_KEY`, `DB_*`, `HOST`, `PORT`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`,
`SERVER_NAME`, `DOMAIN`, `EMAIL`, …). **Nunca leer, imprimir ni commitear `.env`**, la clave de cuenta de servicio
de GCP (`scp-compufinder-*.json`) ni el estado de Terraform (`*.tfstate`, `*.tfvars`).

## Flujo de trabajo

- Ramas: `main`, `dev`, `stageApi` (actual). Un commit por **bloque de trabajo** revisable; el mensaje lista los IDs
  (`BE-003: …`).
- Al empezar/terminar una tarea, actualizar su estado en `TASK.md`.
- **Los commits y pushes los hace el dueño, nunca Claude.** Claude no ejecuta `git add`, `commit`, `push`, `rebase`,
  `reset`, `stash`, `merge` ni nada que cambie el historial o el staging. Git de solo lectura sí.
  Cuando convenga commitear, Claude **sugiere**:
  1. **Sustento:** qué tarea cierra y por qué esos archivos van juntos (y cuáles quedan fuera).
  2. **Comandos listos**, con archivos explícitos (nunca `git add .` ni `-A`).
  3. Commits separados si hay cambios sin relación.
  4. Antes de sugerir: `git status --short` y `git log --oneline -10` en ese momento.
- **Migraciones:** Claude las genera y las revisa, pero **no ejecuta `migrate`** sin preguntar (toca la base).
- El dueño viene de data engineering (Python/Django/Airflow): en este repo se habla técnico de backend; los
  conceptos del front (caché de Next, Server Components) con analogías.
