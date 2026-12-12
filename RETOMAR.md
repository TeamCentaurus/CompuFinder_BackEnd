# Retomar el proyecto (backend)

> Nota para retomar el trabajo otro día. **Actualizada el 2026-12-12, al cerrar la sesión.** Es una foto de ese momento:
> el estado vivo de cada tarea está en `TASK.md`. Si esta nota y `TASK.md` no coinciden, manda `TASK.md`.

---

## 1. En una frase

El backend tiene listo todo lo que el front necesita para los Hitos 1, 2 y 3, y casi todo el 4: catálogo público, lista
v2 con filtros, búsqueda y orden, estadísticas de precio **en US$**, agrupado por modelo con "Dónde comprarlo", ofertas
con conteo de clics y datos para el home. **Nada está commiteado todavía** (§5). Lo siguiente: commitear, rotar la
contraseña (BE-001), mover el repo a la organización `TeamCentaurus` y definir con el equipo del scraper nuevo qué
datos entrega.

## 2. Estado al cerrar

| Tema | Estado |
| ---- | ------ |
| Rama | `stageApi`. Último commit `bf7fe5f` (anterior a estas sesiones) |
| Repo | `github.com/Leonel481/CompuFinder_BackEnd`. Plan: transferirlo a la organización `TeamCentaurus` (§6) |
| Sin commitear | **Todo el trabajo del 10 al 12 de diciembre**: commits sugeridos en §5 |
| Stack | Python 3.14 (uv), Django 5.2 LTS, DRF 3.18; versiones exactas en `uv.lock` |
| Base local | PostgreSQL 16 en WSL, `compufinder_dev`, datos del scraper viejo (3.622 productos, oct-2024 → ene-2025) |
| Migraciones | `products` 0001–0007 en el repo y **aplicadas en local**. La VM sigue sin 0002–0007 |
| Checks | `check`, `test` (111) y `makemigrations --check` pasan |
| Specs | `catalogo-acceso-y-taxonomia`, `products-list-v2`, `estadisticas-precio`: `aprobada`. `producto-agrupado` y `home-precios`: decisiones aceptadas por el dueño e implementadas, **falta que el dueño cambie el estado a `aprobada`** |
| Contrato del front | Actualizado (`../CompuFinder_FrontEnd/docs/backend-requirements.md`): casi todo B-01…B-56 ✅ |
| Seguridad | `.gitignore` reforzado el 2026-12-12 (§4); revisados los archivos a commitear: sin secretos |

## 3. Cómo arrancar la próxima sesión

```bash
cd ~/workspace/CompuFinder_BackEnd
git status --short                                  # ¿se commiteó lo de §5?
uv sync
uv run python manage.py check
uv run python manage.py test
uv run python manage.py runserver 127.0.0.1:8000    # en WSL, no desde Windows
```

- Después de cargar datos nuevos: `uv run python manage.py refrescar_estadisticas` y
  `uv run python manage.py agrupar_productos` (con `--dry-run --verbose-alarms` para revisar antes).
- Si PostgreSQL no responde (WSL reiniciado): `sudo service postgresql start`.
- El front (`npm run dev` en WSL) usa `API_URL=http://127.0.0.1:8000/api/v1` y rutas `/products/...`.

Para empezar con Claude: *"lee RETOMAR.md y TASK.md y sigamos"*.

## 4. Decisiones y hallazgos de estas sesiones

- **Moneda principal: US$** (dueño, 2026-12-12). Las tiendas fijan el precio en dólares y los soles son su conversión.
  Estadísticas, cambio del día, "bajaron hoy" y "en su mínimo" se calculan en US$ (campos con sufijo `_usd`). El front
  debe cambiar R2c/R2f de su `specs/componentes-precio.md`.
- **Agrupado por código de fabricante** (MPN) dentro del nombre, no por similitud de nombres: 352 grupos, 742 ofertas,
  38 modelos en las 3 tiendas. Corrección manual en el admin (fija el producto).
- **Productos vigentes**: los vistos en el último scrape de su tienda (±20 h). Airflow nunca borra: 727 publicaciones
  viejas quedan fuera de las listas.
- **Precios atípicos** en 7 productos (US$ 99.999, 999, 1,00): probablemente errores de la tienda; inflan las
  estadísticas. Propuesta pendiente de aprobar: ignorar días a más de 3× de la mediana de 90 días.
- **Scraper nuevo** (`github.com/TeamCentaurus/pc-scraper-workspace`): proyecto nuevo, no fork; tiendas CGS Computer,
  Computer Shopper, MemoryKings e Impacto (sin Cyccomputer ni Sercoplus); prototipo que guarda JSON y **no escribe
  en la base**; no captura stock, descuento, precio sin oferta ni fecha. El viejo
  (`github.com/RE-Vincent/CompuFinder_scraping`, privado) también tuvo commits nuevos. No atribuir anomalías al
  scraper sin hacer `pull` antes.
- **`.gitignore`**: la clave de GCP se ignora por patrón `scp-compufinder-*.json` (antes solo el nombre exacto),
  `.env.*` (salvo `.env.example`), certificados (`*.pem`, `*.key`, `config/certbot/certs/*`), `*:Zone.Identifier`
  y `.vscode/`.

## 5. Pendiente de commit (los hace el dueño, en `stageApi`)

Antes: `git status --short` y `git log --oneline -5`. Los archivos de modelos, vistas y tests mezclan varias specs:
el commit 4 las agrupa (separarlas exigiría `git add -p`).

```bash
cd ~/workspace/CompuFinder_BackEnd

git add settings/dev.py settings/prod.py
git commit -m "BE-001: quitar credenciales comentadas de settings dev/prod"

git add .gitignore pyproject.toml uv.lock .python-version .dockerignore Dockerfile requirements.txt \
        CLAUDE.md .claude/ docs/infraestructura.md docs/backend-requirements.md
git commit -m "BE-000, BE-004, BE-007, BE-008: reglas para agentes; uv + Python 3.14; Django 5.2 LTS; .gitignore de secretos"

git add products/migrations/0001_initial.py
git commit -m "BE-006: versionar 0001_initial de products"

git add products/models.py products/serializers.py products/views.py products/urls.py products/filters.py \
        products/admin.py products/tests.py products/catalog.py products/grouping.py products/management/ \
        products/migrations/0002_taxonomia_slug.py products/migrations/0003_slug_trigger_y_backfill.py \
        products/migrations/0004_busqueda_e_indices.py products/migrations/0005_estadisticas_precio.py \
        products/migrations/0006_producto_agrupado.py products/migrations/0007_estadisticas_en_usd.py \
        settings/base.py .env.example specs/ TASK.md RETOMAR.md
git commit -m "BE-005, BE-010-013, BE-020-026, BE-030-035, BE-041, BE-042: catálogo público, lista v2, estadísticas en US\$, agrupado por modelo, ofertas y home"
```

`terraform/main.tf`, `terraform/variables.tf` y `terraform/init_vm_dev.sh` quedan **sin commitear**: son cambios
de GCP que ya no se van a usar (el proyecto pasa a AWS). Se decide qué hacer con `terraform/` en la tarea de deploy.

Quedan fuera solos (ignorados): `.env`, la clave de GCP, `*.tfstate`, `*.tfvars`, `.vscode/`,
`docs/backend-requirements.md:Zone.Identifier`.

En el repo del front: `docs/backend-requirements.md` tiene cambios de estas sesiones; commitearlos allá.

## 6. Qué sigue (en orden)

1. 🔴 **Commitear (§5).**
2. **BE-001 casi cerrada** (2026-12-12): `.env` actualizado y VM de GCP apagada. Falta: no reutilizar la contraseña
   vieja en AWS ni en Airflow, y revocar en GCP la clave de cuenta de servicio (`scp-compufinder-*.json`).
3. **Transferir el repo a `TeamCentaurus`** (Settings → Transfer ownership) y luego
   `git remote set-url origin https://github.com/TeamCentaurus/CompuFinder_BackEnd.git`. Actualizar URLs en
   `CLAUDE.md` y docs. Hacer lo mismo con el front.
4. **Definir qué scraper alimenta producción** y escribir `docs/contrato-scraper.md`: columnas y formatos que el
   backend necesita en `products_*` (precio US$ y S/ numéricos, stock, precio sin oferta, destacados, fecha).
5. **Precios atípicos**: aprobar la regla de la mediana (enmienda de `estadisticas-precio`, migración de la vista).
6. Cambiar a `aprobada` las specs `producto-agrupado` y `home-precios` (tarea del dueño).
7. Pendientes que dependen del scraper: BE-029 (precio sin oferta), BE-040 (destacados), BE-043 (especificaciones),
   BE-027 (imágenes en bucket), tareas del DAG (refrescar estadísticas, agrupar, avisar al front).

8. **Infraestructura: de GCP + Terraform a AWS (Amplify)** (decisión del dueño, 2026-12-12). `terraform/` y
   `docs/infraestructura.md` describen GCP y quedan obsoletos: rehacer el plan de deploy (Bloque 5) para AWS. Ojo:
   Amplify Hosting sirve el front (Next.js); Django y PostgreSQL necesitan otro servicio de AWS (p. ej. App Runner,
   ECS o Elastic Beanstalk + RDS): decidir en esa tarea.

## 7. Cosas a recordar

- **Antes del deploy (Bloque 5):** BE-002 (quitar `makemigrations` del arranque), verificar `0001_initial` contra la
  base de la VM (BE-006), aplicar 0002–0007 (necesitan crear las extensiones `pg_trgm` y `unaccent`: el usuario de la
  base debe ser dueño de la base), borrar las imágenes Docker viejas (tienen `.env` y la clave de GCP).
- **Throttling detrás del BFF (BE-003):** todo llega desde la IP de Next → subir `CATALOG_ANON_THROTTLE` o eximir la
  red interna, y definir `NUM_PROXIES` detrás de nginx.
- **PostgreSQL 14 de la VM** sin soporte desde nov-2026: planear la subida en el Bloque 5.
- `uv self update` pendiente (uv local 0.9.5).
- Los datos locales son de ene-2025: `scrape-status` devuelve esa fecha.
