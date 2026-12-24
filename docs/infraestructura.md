# Infraestructura del backend

> 🗑️ **2026-12-23:** la VM de GCP ya no existe y `terraform/` se eliminó del repo. Lo que sigue sobre GCP es historia.
>
> ⚠️ **Obsoleto en lo que respecta a GCP y Terraform** (2026-12-16): el deploy pasa a `docker compose` en local y
> después a AWS (ADR 0011 en `../compufinder-workspace/docs/adr/`). Siguen vigentes los objetivos de red y seguridad
> (§3–§6: Django sin puerto público, sin CORS, admin por túnel). Donde dice Airflow, el objetivo es el scraper nuevo
> con cron (ADR 0014).

> Estado actual y objetivo de la infraestructura de CompuFinder del lado del backend. Escrito el 2026-12-10 desde
> el código de `stageApi` (`docker-compose*.yaml`, `Dockerfile*`, `start-*.sh`, `config/`, `settings/`) y la
> versión **commiteada** de `terraform/` (`main.tf`, `variables.tf`, `init_vm.sh`). Los cambios locales sin
> commitear de `terraform/` no se revisaron. No se abrieron `.env`, `*.tfstate`, `*.tfvars` ni la clave de GCP.
>
> El objetivo (§6) sale de decisiones ya aprobadas en el front: `../CompuFinder_FrontEnd/docs/frontend-architecture.md`
> A0 (Django solo en red interna), A1 (BFF), A2 (caché + webhook), A8 (deploy con `docker compose`), A9a (bucket).

---

## 1. Resumen

| Pieza | Hoy | Objetivo (MVP) |
| ----- | --- | -------------- |
| Nube | GCP, una VM Ubuntu 22.04 creada con Terraform | Igual |
| API | Django + gunicorn en Docker, **puerto 8000 publicado** | Sin puertos publicados; solo red interna de Docker |
| Proxy | nginx en Docker (80/443) → Django | nginx → **Next** (web) ; Next → Django por red interna |
| Base de datos | PostgreSQL **instalado en la VM** (fuera de Docker), puerto 5432 abierto a la subred y a IPs de casa | Solo subred interna (Airflow y Django); acceso de mantenimiento por túnel |
| HTTPS | certbot en contenedor; se edita `nginx.conf` a mano tras obtener el certificado | Automatizado (o Cloudflare delante con certificado de origen) |
| Scraper | Airflow (`CompuFinder_scraping`, otra VM) escribe directo en `products_*`, DAG diario 23:00 UTC (18:00 Lima) | Igual + al final avisa a Next (`/api/revalidate`) |
| Imágenes | URL de cada tienda (`Product.image`) | Bucket con dominio fijo (A9a) |
| Secretos | `.env` en la VM; **una contraseña quedó en git** | Solo `.env`/gestor de secretos; contraseña rotada |

---

## 2. Componentes actuales

```text
                    Internet
                       │  80 / 443 (firewall allow-http / allow-https, 0.0.0.0/0)
                       ▼
┌───────────── VM GCP "scp-backend" (Ubuntu 22.04, IP externa fija + interna 10.128.0.2) ─────────────┐
│                                                                                                    │
│  docker compose (docker-compose.yaml)                                                              │
│  ┌──────────────┐  proxy_pass   ┌──────────────────────────────┐                                   │
│  │ nginx :80/443│ ────────────▶ │ django_app :8000 (publicado) │  gunicorn 4 workers × 4 threads    │
│  │ + certbot    │               │ start-django.sh:             │                                   │
│  └──────────────┘               │  makemigrations → migrate →  │                                   │
│                                 │  collectstatic → gunicorn    │                                   │
│                                 └──────────────┬───────────────┘                                   │
│                                                │ HOST / PORT del .env                              │
│  PostgreSQL (en el host, systemd)  ◀───────────┘                                                   │
│  listen_addresses = '*'   ·  bases: dev y prod                                                     │
│  pg_hba: subred infra /24, red docker, IP casa 1 /24, IP casa 2 /24                                 │
└──────────────────────────────────────▲─────────────────────────────────────────────────────────────┘
                                       │ 5432 (firewall allow-postgresql: 10.128.0.0/20 + IPs de casa + docker)
                         Airflow (otra VM) · DAG diario 23:00 UTC · INSERT/UPSERT en products_*
```

| Archivo | Qué define |
| ------- | ---------- |
| `terraform/provider.tf`, `main.tf`, `variables.tf` | Firewall (80, 443, 5432), IP interna fija `10.128.0.2`, IP externa fija, VM `pd-balanced` con cuenta de servicio |
| `terraform/init_vm.sh` | Instala Docker, docker-compose, PostgreSQL; crea usuario de la VM, usuario y bases de Postgres; abre `listen_addresses='*'` y agrega IPs a `pg_hba.conf` |
| `Dockerfile` | `python:3.14-slim` + uv 0.9.5: `uv sync --locked --no-dev` desde `pyproject.toml`/`uv.lock`, luego copia el repo (filtrado por `.dockerignore`) |
| `docker-compose.yaml` | `django_app` (publica `8000:8000`) + `nginx` (publica 80/443), volúmenes de estáticos y certificados |
| `docker-compose.prod.yaml` | `certbot` (obtiene y renueva certificados cada 12 h) |
| `start-django.sh` | `makemigrations`, `migrate`, `collectstatic`, gunicorn |
| `start-nginx.sh` | Arma `nginx.conf` desde la plantilla con `SERVER_NAME` y `DOMAIN` del `.env` |
| `config/nginx/conf.d/nginx.conf.template` | Hoy activo: server `:80` → Django; bloque HTTPS comentado (se activa a mano) |
| `config/gunicorn/conf.py` | 4 workers, 4 threads, `loglevel = 'debug'` |
| `settings/base.py`, `dev.py`, `prod.py` | `DEBUG` por variable, `ALLOWED_HOSTS`, sin CORS (eliminado, BE-003), base por `DB_*`, JWT 30 días |

Despliegue actual (de `terraform/readme.md`): `terraform apply` → configurar DNS → `docker compose build` →
`up -d` → `up -d cerbot` → descomentar HTTPS en `nginx.conf` → `nginx -s reload`.

---

## 3. Red y puertos

| Puerto | Hoy: quién llega | Riesgo | Objetivo |
| ------ | ---------------- | ------ | -------- |
| 80 / 443 (nginx) | Internet | — | Internet (o solo Cloudflare) |
| 8000 (Django) | Publicado por Docker en la VM; el firewall de GCP no lo abre, pero cualquier regla futura o red interna lo expone | API sin proxy, sin HTTPS | **No publicado** (B-70): solo nginx/Next lo alcanzan en la red de Docker |
| 5432 (PostgreSQL) | Subred `10.128.0.0/20`, red de Docker, **dos IPs de casa (/24)** | Base expuesta a rangos de ISP domésticos; `listen_addresses='*'` | Solo subred interna; mantenimiento por `gcloud compute ssh --tunnel-through-iap` + túnel SSH |
| `/admin/` (por nginx) | Internet | Fuerza bruta contra el admin | Solo por túnel o IP interna (B-72) |

---

## 4. Secretos

| Secreto | Dónde vive hoy | Observación |
| ------- | -------------- | ----------- |
| `SECRET_KEY` de Django | `.env` (y variable de `docker compose`) | También firma los JWT (`SIGNING_KEY`) |
| Usuario/clave de PostgreSQL | `.env`, `terraform.tfvars`, **`terraform.tfstate`** y **historial de git** | 🔴 Estuvo en un comentario de `settings/dev.py` y `prod.py`, pusheado (BE-001: rotar) |
| Clave de cuenta de servicio GCP | `scp-compufinder-*.json` en la raíz del repo (ignorada por git) | Mover fuera del repo (p. ej. `~/.config/gcloud/`) |
| Estado de Terraform | `terraform/terraform.tfstate` local (ignorado) | Contiene contraseñas en texto plano; respaldarlo en un bucket GCS con versionado y acceso restringido |
| Usuario/clave de la VM | `terraform.tfvars` → `init_vm.sh` (metadata de arranque) | La metadata de la VM es legible por quien tenga acceso al proyecto; preferir solo llave SSH / OS Login |
| Certificados TLS | `config/certbot/certs/` (montado) | No versionar |

Regla (`.claude/rules/security.md`): ningún secreto en código ni en comentarios; rotar si aparece.

---

## 5. Hallazgos y riesgos (priorizados)

| # | Hallazgo | Impacto | Tarea |
| - | -------- | ------- | ----- |
| H-01 | Todos los endpoints del catálogo exigen JWT | El BFF del front no puede leer el catálogo sin login | BE-010 (spec `catalogo-acceso-y-taxonomia`) |
| H-02 | Contraseña de PostgreSQL en el historial de git | Acceso a la base si el repo es o fue público | **BE-001** |
| H-03 | PostgreSQL abierto a IPs domésticas y `listen_addresses='*'` | Superficie de ataque directa a la base | BE-003 |
| H-04 | `makemigrations` en el arranque del contenedor | Migraciones generadas en producción, fuera de git | BE-002 |
| H-05 | Django publica `8000`; CORS con credenciales; admin público | Contradice A0/A1 del front | BE-003 |
| H-06 | HTTPS manual (editar `nginx.conf`) y cookies JWT con `secure=False` | Errores humanos al renovar; cookies sin `Secure` | BE-053 |
| H-07 | `gunicorn loglevel = 'debug'` | Logs ruidosos y con más detalle del necesario en prod | BE-003 |
| H-08 | Sin backups programados de PostgreSQL visibles en el repo (hay un `.sql` manual de 2025 fuera del repo) | Pérdida del historial de precios (el activo principal) | BE-054 |
| H-09 | ~~Entorno local `env/` roto (Python 3.10 vs 3.12 del sistema)~~ → resuelto: uv + `.venv` con Python 3.14 (2026-12-10) | — | BE-004 |
| H-10 | ~~`Dockerfile` copia todo el repo (`COPY .`) sin `.dockerignore`~~ → `.dockerignore` agregado (2026-12-10). Las imágenes ya construidas en la VM **sí** tienen `.env` y la clave de GCP: borrarlas tras rebuild | La imagen incluía `.env`, la clave de GCP y `terraform/` | BE-004 |

---

## 6. Objetivo (MVP), alineado con el front

```text
Internet ──▶ Cloudflare (HTTPS, WAF, rate limit; NO cachea HTML)
                 │ 443
                 ▼
┌──────────── VM GCP ──────────────────────────────────────────────────────────┐
│ docker compose (una red interna)                                             │
│  nginx :443 (único puerto publicado)                                         │
│    ├── /            ──▶ next :3000  (front, Cache Components, .next/cache)   │
│    └── /api/revalidate solo desde la IP interna de Airflow                   │
│  next ──▶ django :8000 (sin publicar) ──▶ PostgreSQL (solo subred interna)   │
└──────────────────────────────────────────────────────────────────────────────┘
Airflow (VM interna) ──▶ PostgreSQL (INSERT diario)
                     └─▶ POST https://<sitio>/api/revalidate  (secreto compartido, B-63)
Bucket de imágenes (dominio fijo) ◀── Airflow sube · Next las optimiza (A9a)
```

- **Django no publica puertos** (B-70); el único cliente es Next en la misma red (A0). Con eso, el acceso sin JWT del
  catálogo (spec `catalogo-acceso-y-taxonomia`, D1) deja de ser lectura pública desde internet.
- **CORS fuera** (B-71): el navegador nunca llama a Django.
- **Admin** solo por túnel (B-72).
- **PostgreSQL**: sin IPs de casa; conexión de mantenimiento por IAP/SSH.
- **nginx** con `proxy_buffering off` hacia Next (streaming) y `X-Accel-Buffering: no` (front §4).
- **Deploy**: `docker compose` común para nginx + Next + Django (BE-050); repo de infraestructura o carpeta compartida
  a decidir (hoy cada repo tiene su `docker-compose`).

---

## 7. Operación

| Tema | Hoy | Recomendado |
| ---- | --- | ----------- |
| Logs | stdout de gunicorn/nginx (`docker compose logs`) | `loglevel = 'info'`; Ops Agent de GCP (hay un módulo `ops_agent_policy` descargado en `terraform/.terraform`) |
| Backups | Manual | `pg_dump` diario a un bucket con versionado + prueba de restore mensual (BE-054) |
| Migraciones | Automáticas al arrancar (incluye `makemigrations`) | Solo `migrate`, como paso explícito del deploy (BE-002) |
| Salud | — | Endpoint `GET /healthz` (sin DB) y `scrape-status` como chequeo de frescura de datos |
| Versiones | En el repo: Python 3.14, Django 5.2 LTS (uv.lock). En la VM: imagen vieja `python:3.10` + Django 5.1 hasta el próximo deploy | Fijadas en `uv.lock`; subirlas es tarea aparte |

---

## 8. Historial

- 2026-12-10: versión inicial (Claude) desde una revisión de solo lectura del repo y los archivos commiteados de
  `terraform/`.

## Paso de deploy: tiendas y moneda base (spec `moneda-usd`)

Después de `migrate` y **antes de la primera carga del scraper** (la base arranca vacía, ADR 0016):

```bash
uv run python manage.py sembrar_tiendas   # idempotente: crea/corrige las 5 tiendas con su price_base_currency
```

Nombres exactos: "Computer Shopper", "MemoryKings", "Impacto" y "CompuVision" = USD; "CGS Computer" = PEN. `refrescar_estadisticas`
falla con mensaje claro si una tienda con filas `fx` no es `PEN` (R5).

## Paso de deploy: API key del front (spec `api-keys`, BE-067)

Todo pedido a `/api/v1/products/` necesita `X-Api-Key`. Después de `migrate`, crear la clave del front (se imprime **una vez**;
guardarla como `DJANGO_API_KEY` en el front, nunca en el repo) y, en desarrollo, otra para el `.env` local del front:

```bash
uv run python manage.py crear_api_key frontend-produccion --tier first-party
```

Rotar: crear una nueva, cargarla en el front, desplegar y recién entonces marcar la vieja como `revoked` en el admin.

## Docker compose común (BE-050, ADR 0011)

El compose de la app completa vive en el repo meta: `../compufinder-workspace/deploy/` (`docker-compose.yml`,
`.env.example`, `README.md`). Este repo aporta el `Dockerfile` (imagen `python:3.14-slim`, uv, `CMD start-django.sh`).

- Solo nginx publica un puerto; `django` (gunicorn), `django-internal` (cierre del pipeline, ver abajo) y `postgres:16` (volumen `pgdata`) quedan en la red interna (ADR 0004).
- `start-django.sh` ya **no** corre `makemigrations` (migraciones se generan en dev y se commitean) ni `migrate` por
  defecto: `migrate` y `sembrar_tiendas` son pasos explícitos del deploy (`RUN_MIGRATIONS=1` solo para la primera vez
  en local). Detalle en `deploy/README.md`.
- `next` y `scraper` están declarados en profiles hasta que existan sus Dockerfiles.
- El `docker-compose.yaml` de este repo queda obsoleto para el deploy común; HTTPS/certbot sigue en BE-053.
- La imagen la construye solo `django` (`docker compose build django`); `django-internal` la reutiliza.

## Cierre del pipeline y `PIPELINE_SECRET` (BE-064)

`POST /api/v1/internal/scrape-runs/<id>/close/` (header `x-pipeline-secret`) corre `refrescar_estadisticas` →
`finished_at` dentro de la petición, así que puede tardar minutos. Para no subir el timeout del
servicio público, el compose tiene un servicio aparte, **`django-internal`**: misma imagen y variables que `django`, sin
puertos ni nginx delante, 1 worker y `GUNICORN_TIMEOUT=900` (`config/gunicorn/conf.py` lee `GUNICORN_TIMEOUT`, default
30, y `GUNICORN_WORKERS`, default 4). El scraper lo llama en `http://django-internal:8000/api/v1/internal`.

- Solo red interna: nginx devuelve 404 en `/api/v1/internal/`. `PIPELINE_SECRET` vacío deshabilita el endpoint (403).
  Generarlo con `openssl rand -hex 32`; mismo valor en `django`, `django-internal` y `scraper`.
- Un solo cierre a la vez (`pg_try_advisory_lock`): el segundo recibe 409 "Ya se está cerrando una corrida".
- Si un paso falla, 500 con mensaje fijo (`Pipeline failed`), `finished_at` queda nulo y el detalle va al log; los pasos
  ya aplicados no se revierten (B5).
