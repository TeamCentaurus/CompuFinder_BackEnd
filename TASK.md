# TASK.md — Backlog del backend

> IDs `BE-0xx` (para no confundir con las `T-0xx` del front). Cada tarea dice qué **spec** cubre y qué filas
> **B-xx** del contrato (`../compufinder-workspace/docs/contrato-api.md`) cierra.
> Estados: `[ ]` pendiente · `[~]` en progreso · `[x]` hecha · `[—]` cancelada. Cómo se actualiza: al final.

## 📍 Dónde quedamos (2026-12-10)

Repo preparado para trabajar con agentes y specs (misma metodología que el front). Contrato B-xx verificado contra
`stageApi`: la mayoría está **parcial o falta**. Spec `catalogo-acceso-y-taxonomia` aprobada e implementada (Bloque 1, 2026-12-11).

**Antes que nada (seguridad):** BE-001.

---

## Plan

| Bloque | Para qué hito del front | Tareas |
| ------ | ----------------------- | ------ |
| **0. Seguridad e higiene** | ya | BE-001 → BE-008 (pendientes: 001, 002, 003, 006) |
| **1. Acceso y taxonomía** | Hito 1 (layout) | BE-010 → BE-013 |
| **2. Producto y precios** | Hito 2 (detalle) | BE-020 → BE-027, BE-029 |
| **3. Catálogo** | Hito 3 (filtros, búsqueda, orden) | BE-030 → BE-035 |
| **4. Home** | Hito 4 | BE-040 → BE-043 |
| **5. Deploy** | Hito 6 | BE-050 → BE-054 |

## Specs

| Spec | Bloque | Estado |
| ---- | ------ | ------ |
| `specs/catalogo-acceso-y-taxonomia.md` | 1 | **aprobada** (2026-12-10): D1–D6 con la recomendación |
| `specs/products-list-v2.md` | 2–3 | **aprobada** (2026-12-11): D1–D7 con la recomendación |
| `specs/producto-agrupado.md` | 2 | **borrador** (2026-12-11) con el análisis de BE-023 (§0): D1–D10 por decidir |
| `specs/estadisticas-precio.md` | 2 | **aprobada** (2026-12-11): D1–D8 con la recomendación |
| `specs/home-precios.md` | 2, 4 | **borrador**, decisiones aceptadas por el dueño el 2026-12-12 (D1/D3 → US$; C1–C3); falta marcar `aprobada` |

Orden de implementación propuesto: `products-list-v2` → `estadisticas-precio` (agrega campos y órdenes a la lista
v2) → `producto-agrupado` (reusa la forma de oferta de v2).

---

## Bloque 0 — Seguridad e higiene

- [ ] **BE-001** 🔴 Rotar la contraseña de PostgreSQL (tarea del dueño)
  - ⚠️ 2026-12-16: **el repo `TeamCentaurus/CompuFinder_BackEnd` es público** → la contraseña del historial se
    considera filtrada. Rotarla antes de cualquier despliegue (docker compose o AWS).
  - Por qué: la contraseña del usuario de la base estuvo escrita en un comentario de `settings/dev.py` y
    `settings/prod.py`, **commiteada y pusheada** en `main`, `dev` y `stageApi` (commits `965e5e1`, `f4be9f5`).
    Claude quitó el comentario el 2026-12-10 (sin commitear), pero **sigue en el historial de git**: borrarlo no
    alcanza. Además la base de dev aparecía con IP pública.
  - Pasos: `ALTER USER … WITH PASSWORD '…'` en la VM → actualizar `.env` de Django y la conexión de Airflow →
    verificar que el DAG y la API conectan. Revisar en GitHub si el repo es **público** (si lo es, tratarlo como
    filtrado). Opcional: reescribir el historial (`git filter-repo`) — solo después de rotar.
  - Done when: la contraseña vieja ya no funciona; Django y Airflow conectan con la nueva.
  - 2026-12-12 (dueño): `.env` actualizado y la VM de GCP apagada; el proyecto deja GCP/Terraform y pasa a AWS
    (Amplify). Falta confirmar: (1) que la contraseña vieja no se reutilice en AWS ni en Airflow; (2) revocar en GCP
    la clave de cuenta de servicio (`scp-compufinder-*.json`), que además está dentro de imágenes Docker viejas.
  - 2026-12-23 (dueño): la VM de GCP ya no existe y GCP queda descartado; se elimina `terraform/`. Revocar la clave de
    GCP deja de ser un pendiente (decisión del dueño). Falta: (1) que la contraseña vieja no se reutilice; (2) limpiar
    el historial de git.

- [x] **BE-002** Quitar `makemigrations` del arranque del contenedor
  - Ref: `start-django.sh`. Generar migraciones en producción crea archivos que no están en git y pueden divergir.
    Queda solo `migrate` (y mejor como paso explícito del deploy).
  - Done when: `start-django.sh` no corre `makemigrations`; las migraciones salen del repo.
  - Hecho 2026-12-18 (lo resolvió BE-050): `start-django.sh` solo corre `migrate` con `RUN_MIGRATIONS=1` (default 0) y
    `collectstatic`; sin `makemigrations` (verificado con grep).

- [~] **BE-003** Red: Django sin puerto público, admin y CORS (B-70, B-71, B-72)
  - Ref: `docs/infraestructura.md` §3 y §5. Depende del deploy del front (mismo `docker compose`).
  - Done when: `8000` sin publicar; `/admin/` solo por túnel; CORS fuera; Postgres sin IPs de casa en `pg_hba.conf`.
  - Hecho 2026-12-18 (sin commitear, rama `chore/red-y-backups`): CORS fuera (B-71): `corsheaders` fuera de
    `INSTALLED_APPS`/`MIDDLEWARE`/settings y de `pyproject.toml`/`uv.lock`; tests `products/test_red.py` (B-71).
    `docker-compose.yaml` aislado: `8000` solo en `127.0.0.1`; el compose común (`deploy/`) ya no publica `django`.
  - Hecho en el repo meta (2026-12-19): (a) `/admin/` (B-72) con 404 en `deploy/nginx/default.conf` y túnel con
    `deploy/docker-compose.admin.yml`. Pendiente:
    (b) Throttle: detrás del BFF todo llega con la IP de Next; subir `CATALOG_ANON_THROTTLE` en `deploy/.env` o decidir
    eximir la red interna (cambia la spec `catalogo-acceso-y-taxonomia` R2). (c) `pg_hba.conf` es de la VM/Terraform
    (obsoleto por ADR 0011: Postgres ya es un contenedor sin puertos). (d) Probar con `next` levantado (profile `next`).

- [~] **BE-006** 🔴 Migraciones de `products` no versionadas (bloquea BE-011)
  - En git solo está `products/migrations/__init__.py`: el `0001_initial` se genera **dentro del contenedor** en
    cada arranque (BE-002). `makemigrations --check` en local propone crear `0001_initial` desde cero.
  - El respaldo (BE-008) muestra que en la base figuran aplicadas `products` **0001 a 0007** (oct-2024 → ene-2025),
    y ninguna está en git. Su esquema (`products_*`) coincide con el modelo actual.
  - Pasos: generar en local un `0001_initial` nuevo y verificar contra la base restaurada (BE-008) que
    `migrate --plan` no pide nada. Django ignora las 0002–0007 registradas sin archivo. Commitearlo. En prod ya
    figura como aplicado en `django_migrations`: **no** correr `migrate` hasta confirmar que coinciden.
  - Hecho (2026-12-10, local): `products/migrations/0001_initial.py` generado con Django 5.2.20. Contra la base
    restaurada: `migrate --plan` sin operaciones; columnas, tipos, `UNIQUE` y FKs iguales. Solo difieren los nombres
    de 3 índices automáticos de FK (`products_price_product_6042ff01`, `products_product_entity_id_133e127e`,
    `products_stock_product_e715b343`), herencia de renombres viejos: mismas columnas, y Django los ubica por
    columna, no por nombre. Nota: `code` en `price`/`stock` tiene índice duplicado (`*_code_index` + el de la FK).
  - Falta: confirmar lo mismo contra la base de la VM antes del deploy (Bloque 5).
  - Done when: `0001_initial.py` en git, `makemigrations --check` limpio y `showmigrations` en prod sin pendientes.

## Bloque 1 — Acceso y taxonomía (Hito 1 del front) · Spec: `specs/catalogo-acceso-y-taxonomia.md`

- [x] **BE-010–BE-013** cerradas 2026-12-11 (pendiente de commit) → ver "Done".

## Bloque 2 — Producto y precios (Hito 2 del front)

- **Cerradas 2026-12-11 (pendiente de commit)** — specs `products-list-v2` y
  `estadisticas-precio`: BE-020, BE-021, BE-022, BE-026, BE-030–BE-035 (marcadas `[x]`).
  - Código: `products/catalog.py` (queryset con vigencia/stock/estadísticas y `CatalogOrderingFilter`),
    `CatalogFilter` en `filters.py`, `SerializerProductV2`, `PriceListView` por día, comando
    `refrescar_estadisticas`. Migraciones `0004_busqueda_e_indices` (índices, `pg_trgm`, `unaccent`,
    `products_unaccent`, GIN trigram) y `0005_estadisticas_precio` (vista materializada `products_pricestats`).
  - 69 tests pasan (46 nuevos, uno por E*/B*). `check` y `makemigrations --check` limpios. Contrato actualizado.
  - Verificado en la base local (2026-12-11): migraciones 0004/0005 aplicadas; `refrescar_estadisticas` < 1 s
    (3.622 filas); mín/máx/promedio/días/`first_seen_at` iguales a un cálculo manual en 3 productos; API con datos
    reales: 2.895 vigentes de 3.622, respuestas en 10–75 ms.
  - Pendiente fuera de este repo: tarea `calcular_estadisticas_90d` en el DAG (BE-022, D2 de la spec).
  - Hallazgos: (1) el 2025-01-20 ningún precio cambió → `-price_drop` sin bajas ese día (10 de 86 días sin bajas;
    el front ya cae a `-discount`). (2) En Cyccomputer `price_usd` es fijo y `price_pen` varía: la tienda publica en
    US$ y los soles son conversión; la ola de 1.948 bajas del 2025-01-17 parece tipo de cambio → dato para BE-025
    (B-43) y para decidir si "Bajaron hoy" debe ignorar cambios solo por tipo de cambio.

- [x] **BE-020** `products-list` / `product-detail` v2: precios como Decimal (no `float`), `category`/`brand`/`company`
  como objeto `{name, slug}`, `image_url`, `offer_url`, `in_stock` (B-07–B-12). Spec: `products-list-v2.md`.
- [x] **BE-021** `prices/?code=` con rango de fechas (`desde`/`hasta`) y sin 404 cuando no hay datos (B-03).
- [x] **BE-022** Estadísticas: `price_min_90d`, `price_max_90d`, `price_avg_90d`, `price_change_1d` (B-40, B-41, B-62).
  Decidir: calculadas por Airflow en una tabla o vista materializada (recomendado) vs `annotate` en cada request.
- [x] **BE-023** 🟡 **Decisión: agrupar por modelo** (B-50, DESIGN del front §11.4). Hoy cada `Product` es la
  publicación de **una** tienda (`company` FK); no existe "el mismo modelo en varias tiendas". El detalle del front
  ("Dónde comprarlo") lo asume. Hay que decidir la estrategia de emparejamiento (código de fabricante, nombre
  normalizado, manual) antes de su spec. Es la decisión de modelo de datos más grande del MVP.
  - Análisis hecho (2026-12-11, base local) → `specs/producto-agrupado.md` §0: MPN en el nombre en Cyccomputer
    (78 %) e Impacto (97 %), no en Sercoplus; 274 pares Cyccomputer↔Impacto por MPN exacto (183 vigentes), ~100
    de Sercoplus por contención; errores de MPN detectables por diferencia de precio. Agrupar afecta al ~6–8 % de
    los vigentes. Airflow hace upsert por `code` sin tocar columnas nuevas: una FK nullable sobrevive al scrape.
  - Implementado 2026-12-12 con BE-024 (pendiente de commit): `ProductGroup`, `Product.group` (nullable) y
    `group_locked` (`db_default`), `OfferClick`; migración `0006_producto_agrupado`; `products/grouping.py` +
    `manage.py agrupar_productos [--dry-run] [--verbose-alarms]`; admin con corrección manual; `offers`,
    `canonical_code`, `stores_with_stock`; `offers/<code>/` y `offers/<code>/click/`. 92 tests pasan (23 nuevos).
  - Verificado en la base local (2026-12-12): 0006 aplicada; `agrupar_productos` → 352 grupos, 742 ofertas
    (275 Cyccomputer+Impacto, 39 Impacto+Sercoplus, 38 en las 3 tiendas); 9 alarmas de precio (los MPN errados
    esperados), 30 duplicados, 9 conflictos; segunda corrida sin cambios. Muestra revisada a mano: correcta. Los
    9 endpoints responden 200 con `runserver`.
  - Ruido conocido: la regla de Impacto toma paréntesis que no son MPN (`(16gbx2)`, `(2x16gb)`); no forman grupos
    (una sola tienda) pero aparecen como duplicados/conflictos. Afinar la regla si molesta.
  - Pendiente fuera de este repo: correr el comando después de cada scrape (D6: cron o tarea del DAG).
  - Hallazgo para `products-list-v2`: 727 de 3.622 productos ya no los publica su tienda (Airflow nunca borra).
- [x] **BE-024** Ofertas y clics: `GET offers/:id`, `POST offers/:id/click` (B-51, B-52). Depende de BE-023.
- [x] **BE-025** Origen del precio `store`/`fx` y fuente del tipo de cambio (B-43). Requiere dato del scraper.
- [x] **BE-026** `first_seen_at` (B-45): `Min(price.datetime_scraper)` por producto.
- [ ] **BE-027** Imágenes en bucket (B-61, B-73): Airflow sube, Django devuelve la URL.
- [ ] **BE-029** Guardar el precio sin oferta (precio tachado de la tienda) para mostrar "antes S/ X".
  - Hoy el scraper lee `regular-price` solo para calcular `discount` y no lo guarda (`Funciones.py` del repo local
    del scraper, sin actualizar con `pull`): del precio anterior en US$ se puede reconstruir
    `price_usd / (1 + discount)`, el de S/ no.
  - Propuesta: columnas `regular_price_usd` y `regular_price_pen` en `products_product` y `products_price`,
    **nullable** (Airflow no se rompe mientras no las envíe); el scraper las llena cuando la tienda muestra precio
    tachado; la API las expone en lista, detalle y `prices/`.
  - Contrato: no tiene fila B-xx; acordar con el front (fila nueva) antes de la spec.
  - Spec: `specs/precio-regular.md` (por redactar). Toca también `CompuFinder_scraping`.
  - Done when: spec aprobada, columnas en la base con migración, scraper guardando el dato, API exponiéndolo con tests.

## Bloque 3 — Catálogo (Hito 3 del front)

- [x] **BE-030** Búsqueda `search=` en `products-list` (nombre, marca), orden por relevancia (B-20, B-26).
  Hoy existe `product-name/?name=` (icontains) como endpoint aparte. Considerar `pg_trgm` (ya comentado en el modelo).
- [x] **BE-031** Filtros `in_stock`, `has_discount` en `products-list` (B-21, B-22); hoy el descuento es otro endpoint.
- [x] **BE-032** Filtros por slug y por `price_pen__gte/lte` (B-29, parte de B-01).
- [x] **BE-033** Orden `-price_drop`, `-discount`, `-created_at` (B-23, B-24, B-25) + `created_at` (B-14).
- [x] **BE-034** `max_limit` y `limit=24` (B-30).
- [x] **BE-035** Productos parecidos: `exclude=<code>` (B-56).

## Bloque 4 — Home (Hito 4 del front)

- **Cerradas 2026-12-12 (pendiente de commit)** — spec `home-precios` y
  enmienda "moneda principal US$" (§9b de `estadisticas-precio` y `products-list-v2`): BE-041, BE-042, BE-025.
  Estadísticas en US$ con sufijo `_usd`, `price_last_changed_at`, `at_min_90d`, `-below_avg`, `include=series`,
  origen del precio, filtros y orden por `price_usd`. Migración `0007_estadisticas_en_usd` (solo la vista).
  111 tests pasan (19 nuevos). Contrato actualizado.
  - Verificado en la base local: 0007 aplicada, estadísticas en US$ iguales a un cálculo manual en 3 productos;
    689 productos en su mínimo de 90 días; los 11 endpoints responden 200.
  - ⚠️ Hallazgo (sin atribuirlo todavía al scraper: revisar tras `pull`): 7 productos con precios atípicos en el
    historial (US$ 99.999 en 4 de Impacto, US$ 999 en 1 de Sercoplus, US$ 1,00 / 18,00 en 2 de Impacto). Inflan
    `price_avg_90d_usd`/`price_max_90d_usd` y salen primeros en `-below_avg` ("En su precio más bajo"). Decidir
    regla para excluir atípicos de las estadísticas (spec chica, enmienda de `estadisticas-precio`).

- [ ] **BE-040** Scraper: capturar "destacado/oferta" por tienda (B-60) → `is_featured` (B-44), filtro (B-27),
  `featured_count` en taxonomía (B-86). Cambio en `CompuFinder_scraping`.
- [x] **BE-041** Filtro `at_min_90d` (B-28).
- [x] **BE-042** Serie de 30 días bajo demanda (B-42).
- [ ] **BE-043** Especificaciones (B-15).

## Bloque 3b — Moneda (spec cross-repo `moneda-usd`, aprobada 2026-12-16) · Issue #18 · rama `feat/moneda-usd`

- [x] **BE-060** Migración `0008`: `price_usd_source`, `fx_rate`, `fx_date` + CHECK (D4) en `products_product` y
  `products_price`; `products_company.price_base_currency` ; tabla `products_exchangerate` (D5).
  - Spec: `../compufinder-workspace/specs/moneda-usd.md` (§4.1, B1, B4). Todas con `db_default` o nullable (ADR 0006).
  - Done when: `makemigrations --check` limpio, B1/B4 con test, contrato-scraper §5 y contrato-datos §2 actualizados.
  - Hecho 2026-12-17 (sin commitear, sin `migrate`): `Be060EsquemaTests`. Moneda base por tienda: comando
    `sembrar_tiendas` (nombres exactos, paso de deploy en `docs/infraestructura.md`); R5 como guarda en `refrescar_estadisticas`.
  - Filtro `price_drop=true|false` (fila B-88, `PriceDropFilterTests`); `-price_drop` ordena sin filtrar.
- [x] **BE-061** Migración `0009`: vista `products_pricestats` en moneda base (R4–R6, R8, D2 umbral 0,5 % en
  `settings.PRICE_DROP_MIN_PCT`). Spec: `moneda-usd` E6–E8, B6, B7. Hecho 2026-12-17: `Be061EstadisticasMonedaBaseTests`.
- [x] **BE-062** Serializers, filtros, orden y `prices/` (§4.2; D6 solo `discount_pct`); filas B-01, B-03, B-06, B-10,
  B-23, B-24, B-28, B-40–B-43 del contrato. Spec: `moneda-usd` E9, E10. Hecho 2026-12-17: `Be062Be063ApiTests`.
  Pendiente: `contract-reviewer`.
- [x] **BE-063** Estadísticas por oferta en `offers[]` (D8) → fila **B-87** nueva. Hecho 2026-12-17.
  - Tarea del front en la misma feature: T-023 (tipos, adaptador, muestras) y T-024 (`PriceTag`, veredicto).

## Bloque 5 — Deploy (Hito 6 del front)

- [x] **BE-050** `docker compose` común con el front (nginx + Next + Django), solo nginx publica (B-70). Ver `docs/infraestructura.md`.
  - Issue #20, rama `feat/compose-comun`. Compose en `../compufinder-workspace/deploy/` (ADR 0011, decisión 2026-12-17).
  - Hecho 2026-12-17: nginx + django + postgres 16 + `next`/`scraper` en profiles (faltan sus Dockerfiles);
    `start-django.sh` sin `makemigrations`/`migrate` por defecto; `CMD` en el Dockerfile; gunicorn sin `--chdir`.
  - Probado 2026-12-18 con Docker en WSL (proyecto desechable `cf-prueba`, base vacía, borrado con `down -v`):
    `config` válido; postgres, django y django-internal healthy; `scrape-status/` 200 por nginx; `/api/revalidate` y
    `/api/v1/internal/` 404 por nginx; endpoint interno 403 sin secreto; `sembrar_tiendas` OK; cierre de corrida 200.
  - Deuda de `settings/prod.py` (junto a BE-053, HTTPS): cookies `Secure`, `SECURE_PROXY_SSL_HEADER`, `CSRF_TRUSTED_ORIGINS`.
  - Depende de B-74 (throttle): detrás del BFF todo llega desde la IP de Next; eximir la red interna antes de producción.
  - Done when: `docker compose -f deploy/docker-compose.yml config` válido y /api/v1 responde por nginx.
- [x] **BE-051** Tabla `products_scraperun` (`ScrapeRun`, migración `0010`) y `scrape-status/` desde `finished_at`.
  - Spec: `../compufinder-workspace/specs/carga-scraper.md` §3.2, R9; issue #21, rama `feat/scrape-run`.
  - Hecho 2026-12-18 (sin `migrate`): defaults en la base (`status 'running'`, `stores '{}'`), CHECK de status.
    `scrape-status/` = `finished_at` de la última corrida `ok`/`partial` cerrada; respaldo al último `datetime_scraper`
    **solo si la tabla no tiene ninguna fila** (transición); con corridas pero ninguna cerrada devuelve `null`.
  - La parte del webhook de revalidación (antes en esta tarea) pasa al scraper (SC-032).
- [x] **BE-064** Cierre del pipeline: `manage.py cerrar_corrida <id>` + `POST /api/v1/internal/scrape-runs/<id>/close/`
  (header `x-pipeline-secret`, env `PIPELINE_SECRET`, comparación en tiempo constante; 403 sin secreto o sin configurar,
  sin throttling). Spec `carga-scraper` R10, D2, B5. Hecho 2026-12-18: `products/pipeline.py`, tests `CerrarCorridaTests`.
  - El cierre corre dentro de la petición: servicio aparte `django-internal` (1 worker, `GUNICORN_TIMEOUT=900`, sin puertos);
    el servicio público conserva 30 s. nginx bloquea `/api/v1/internal/` (deploy/). Un solo cierre a la vez (advisory lock).
- [ ] **BE-052** Más populares para pre-generar (B-54, B-55).
- [ ] **BE-053** HTTPS automatizado (hoy se edita `nginx.conf` a mano tras certbot).
- [~] **BE-054** Backups de PostgreSQL programados y probados (restore).
  - Hecho 2026-12-18 (sin commitear): `backup/` (servicio `backup`: `loop.sh` diario a `BACKUP_TIME` Lima, `backup.sh`
    con `pg_dump -Fc` + validación + retención, `restore-check.sh`, `restore.sh`, README con el
    restore). Probado con un PostgreSQL 16 desechable local (backup, retención, restore-check, restore, bloqueo de la
    base real sin `CONFIRM_OVERWRITE`). Docker no está disponible en WSL: la imagen y el compose no se construyeron.
  - Servicio integrado por el lead en `deploy/docker-compose.yml`. Pendiente: probar el build con Docker; copia
    fuera del host; alerta si falla.

## Bloque 6 — Beta en AWS (specs aprobadas 2026-12-20) · rama `feat/beta-esquema-y-api-keys`

Todas sin `migrate` (migraciones `0011` y `0012` generadas y revisadas). Hecho 2026-12-21 (sin commitear).

- [x] **BE-066** Columna `products_product.mpn` varchar(80) NULL; `extract_mpn(store, name, mpn)` usa `normalize(mpn)` y la regex como respaldo.
  - Spec: `../compufinder-workspace/specs/mpn-producto.md` (R5, R6). Done when: E1, E5, E6 con test (`Be066MpnTests`); contratos actualizados.
- [x] **BE-068** Columna `products_product.image_source` varchar(300) NULL. Spec: `imagenes-s3.md` (D1). Done when: columna nullable con test
  (`Be068ImageSourceTests`); `image_url` sigue devolviendo `image` tal cual; B-61/B-73 anotadas en el contrato.
- [x] **BE-071** `products_product.group_source` (CHECK `mpn|llm|manual`, NULL) y tabla `products_matchdecision` (caché del LLM, R8) en el admin;
  el admin pone `group_source='manual'` al cambiar el grupo y en "Separar y fijar". Spec: `homologacion-productos.md` (D2, D3).
  Done when: `Be071HomologacionTests`; diccionario en `contrato-datos.md`.
- [x] **BE-065** `sembrar_tiendas` con CompuVision (USD). Spec: `tienda-compuvision.md` (E1). Done when: `Be065CompuVisionTests`.
- [x] **BE-078** Moneda base de Impacto `PEN` → `USD` en `sembrar_tiendas`. Spec: `moneda-usd.md` (D1, E7b). Sin migración; en cada base: `sembrar_tiendas` y `refrescar_estadisticas`.
- [x] **BE-067** API keys: `djangorestframework-api-key` 3.1, modelo `products.ApiKey` (+ `tier`, `last_used_at`), header `X-Api-Key`, 401 sin clave,
  cuota por clave (2000/min first-party, 60/min external), 401 por IP (B4), `crear_api_key` y admin. Spec: `api-keys.md` (D1–D3, R1–R7).
  Done when: `Be067ApiKeysTests` (E1–E5, E8, B1–B4); contrato (B-74 ✅, fila **B-89**) y `contrato-datos` actualizados.
  - Despliegue: T-924 (front) va **junto** con BE-067. Crear la clave del front con
    `uv run python manage.py crear_api_key frontend-<entorno> --tier first-party` (la imprime una vez) y cargarla como `DJANGO_API_KEY`.
  - Los tests del catálogo ahora mandan una clave (`PublicCatalogTestCase`); los `assertNumQueries` suman 1 por la búsqueda de la clave.

### Producción y homologación · rama `feat/produccion-y-grupo-nombre`

- [~] **BE-069** Settings de producción (R4) y copia de los backups a S3 (R5); compose de la Lightsail (R2, R3) en `deploy/` (meta).
  - Spec: `../compufinder-workspace/specs/despliegue-beta.md` (R3–R5, E3, E4, E6).
  - Done when: `check --deploy` sin avisos críticos; E3, E4 y E6 verificados en la Lightsail.
  - Hecho 2026-12-21 (parte de este repo): `settings/prod.py` (proxy https, cookies `Secure`, `ALLOWED_HOSTS` sin `*`, logs a
    stdout; `check --deploy` deja W004 y W008 a propósito, motivo en `prod.py`), cookies JWT `Secure`, `backup/` sube a
    `BACKUP_S3_URI` (salida 4 si falla) con AWS CLI 2.44.6. Tests `products/test_produccion.py`; imagen probada con un
    PostgreSQL desechable sin red.
  - Falta: compose y nginx en `deploy/`, `.env.example`, y verificar E3, E4 y E6 en la Lightsail.
- [ ] **BE-070** Workflow de GitHub Actions: tests, build y push de la imagen de Django a ECR con OIDC (R1).
  - Spec: `despliegue-beta.md`. Espera la cuenta AWS (A6, A13).
  - Done when: al mergear a `main` queda en ECR la imagen etiquetada con el SHA.
  - 2026-12-22 (sin commitear): `.github/workflows/ci.yml` (tests en cada PR; `compufinder-django` y
    `compufinder-backup` a ECR en `main`; un release solo re-etiqueta la imagen de ese SHA, ADR 0015). Publicar se salta mientras falte la variable del repo
    `AWS_REGION` (`AWS_ROLE_ARN` es un secret: el repo es público). Pendiente: cuenta AWS y verificar la primera publicación.
- [x] **BE-072** Retirar `agrupar_productos` del cierre de corrida (R12).
  - Spec: `homologacion-productos.md`. Sale en el mismo lote que SC-050: no desplegar uno sin el otro.
  - Done when: el cierre de corrida no corre el comando; el admin de grupos sigue igual.
  - Hecho 2026-12-22 (sin commitear): el cierre queda en `refrescar_estadisticas` → `finished_at`; "Liberar" pone
    `group_source = NULL`; el comando se conserva para uso manual con advertencia.
- [x] **BE-073** Columna `products_productgroup.name` varchar(200) NULL sin default (D7, opción b); editable y buscable en el admin.
  - Spec: `homologacion-productos.md` (D7, tarea 2b). Sin cambios de API. La escribe el scraper al crear el grupo (SC-050/051).
  - Done when: `check`, `test` y `makemigrations --check` verdes.
  - Hecho 2026-12-21 (sin commitear, sin `migrate`): migración `0013_productgroup_name`, tests `products/test_grupo_nombre.py`.
- [x] **BE-074** Filtros del home en `products-list`: `price_verdict` (B-90), `price_drop_min_pct` (B-91) y `best_offer` (B-92).
  - Spec: `../compufinder-workspace/specs/backend/filtros-home.md` (aprobada 2026-12-21). Sin campos ni migraciones.
  - Done when: E1–E7 y B1–B6 con test, `check`/`test`/`makemigrations --check` verdes y filas B-90 a B-92 del contrato.
  - Hecho 2026-12-22 (sin commitear): `with_price_verdict` y `best_offer_condition` en `products/catalog.py`;
    tests `products/test_filtros_home.py`.
- [x] **BE-075** `product_count` de `category-list`, `brand-list` y `company-list` cuenta solo productos vigentes (B-04, B-05, B-06).
  - Spec: `catalogo-acceso-y-taxonomia.md` (R7, D4: con o sin stock); vigente = `products-list-v2.md` R3.
  - Done when: el conteo coincide con `products-list`, los de 0 siguen saliendo, una sola consulta, `check`/`test` verdes.
  - Hecho 2026-12-21 (sin commitear): `with_is_current` en `products/catalog.py`, compartida con el catálogo;
    tests `products/test_taxonomia.py`. Sin cambios de forma ni de nombres en la API.

---

- [x] **BE-076** Un backup con productos no se restauraba: `products_unaccent` dependía del `search_path`, que `pg_restore` deja vacío.
  - Spec: `despliegue-beta.md` (E6). Migración `0014_unaccent_sin_search_path` (reversible; el índice no se reconstruye).
  - Done when: `restore-check.sh` y `restore.sh` terminan ok con datos; test con `search_path` vacío.
  - Hecho 2026-12-21 (sin commitear, sin `migrate` local): tests `products/test_restauracion.py`; probado en Docker desechable.
    Además, `control_socket_disable` en `config/gunicorn/conf.py` (error de gunicorn 27 en cada arranque).
  - Falta: aplicar 0014 antes de sacar el primer backup real. Un dump hecho antes de 0014 corta `restore.sh` y
    `restore-check.sh` al llegar a ese índice.

---

- [x] **BE-077** Reintentar los backups que no llegaron a S3 (aprobada por el dueño 2026-12-21).
  - Spec: `despliegue-beta.md` (R5). Done when: pendientes se reintentan el mismo día y en las corridas siguientes; la
    retención no deja crecer el disco; tests con doble de `aws`.
  - Hecho 2026-12-21 (sin commitear): marca `<dump>.uploaded`, `backup.sh upload-only`, reintentos en `loop.sh`
    (`BACKUP_UPLOAD_RETRIES`, `BACKUP_UPLOAD_RETRY_WAIT`); un pendiente vencido se borra con error en el log.
    Tests `products/test_backup_reintentos.py`.

---

## Done

- [x] **BE-010** Catálogo `GET` sin JWT + throttling (H-01) — R1, R2, E1–E3, B5
- [x] **BE-011** `slug` en `Company`, `Brand`, `Category`: migración, migración de datos y trigger (B-64) — R3–R6, E6–E8, B1, B2, B6
- [x] **BE-012** `category-list`, `brand-list`, `company-list` con `slug` y `product_count` (B-04, B-05, B-06) — R7, R8, E4, E5, E10, B3
- [x] **BE-013** `GET scrape-status/` (B-53) — R9, E9, B4
  - Done when (las cuatro): spec `aprobada`, tests de todos sus E*/B* pasan, filas B-xx actualizadas en el contrato.
  - Cerradas 2026-12-11 (pendiente de commit): `PublicCatalogMixin` (sin auth + `AnonRateThrottle`, límite
    `CATALOG_ANON_THROTTLE`, default 100/min); migraciones `0002_taxonomia_slug` y `0003_slug_trigger_y_backfill`
    (función `products_slugify`, trigger `products_*_set_slug`, backfill); listas con `slug` y `product_count`
    (1 consulta); `scrape-status/`. 23 tests pasan. Aplicadas en la base local: 0 slugs nulos, 0 choques.
  - ⚠️ Para BE-003: detrás del BFF todo llega desde la IP del servidor de Next → subir el límite o eximir la red
    interna; y definir `NUM_PROXIES` detrás de nginx (si no, `X-Forwarded-For` permite saltarse el límite).
- [x] **BE-004** Entorno local y tooling: uv + Python 3.14
  - Hecho (2026-12-10): `pyproject.toml` + `uv.lock` + `.python-version` (3.14) reemplazan `requirements.txt`;
    `.venv/` con `uv sync`; `Dockerfile` en `python:3.14-slim` con `uv sync --locked --no-dev`; `.dockerignore`
    (H-10: la imagen ya no lleva `.env` ni la clave de GCP); comandos en `CLAUDE.md`, `.claude/` y docs pasan a
    `uv run python manage.py …`. `check` pasa en local.
  - Causa del `env/` roto: se creó con Python 3.10.12 en otra ruta (`/home/leo-unix/leo_workspace/...`); su
    `activate` exporta ese `VIRTUAL_ENV`, que además confunde a uv. Borrar `env/` y elegir `.venv/bin/python` en el IDE.
  - Decisión del dueño (2026-12-10): **Docker se deja para el final** (Bloque 5, BE-050). El `Dockerfile` y
    `.dockerignore` ya apuntan a uv/3.14, pero no se construyen ni se validan hasta entonces.
  - Falta: (1) base de datos local → **BE-008**; (2) `uv self update` (uv local 0.9.5) y luego
    `uv python upgrade 3.14` (instalado 3.14.0).
  - Opcional: `ruff` como linter + hook de Claude (modelo: `.claude/hooks/lint-file.sh` del front).
  - Done when: `manage.py check` y `manage.py test` corren en local contra el Postgres local (BE-008).
  - Cerrada 2026-12-10 (pendiente de commit): `check` y `test` corren en local contra Postgres. Queda opcional `uv self update`.
- [x] **BE-005** Bug: `stock/?code=` devuelve **precios**
  - `StockListView.get_queryset` filtra `Price` en vez de `Stock`. Spec chica o test directo (es un bug, no una feature).
  - Done when: `stock/?code=X` devuelve filas de `products_stock`, con test.
  - Cerrada 2026-12-10 (pendiente de commit): `StockListView` consulta `Stock`; 3 tests en `products/tests.py`
    (`test_be005_*`). Probado con datos del respaldo: 200 con filas de stock.
- [x] **BE-007** Subir Django 5.1 → 5.2 LTS y el stack (2026-12-10, junto con BE-004)
  - En `uv.lock`: Django 5.2.20, DRF 3.18.3, django-filter 26.2, SimpleJWT 5.5.1, django-cors-headers 4.9.0,
    django-environ 0.14.0, django-extensions 4.1, psycopg2-binary 2.9.13, gunicorn 27.0.1. Quitado
    `django-rename-app` (no se usaba). Elegido 5.2 LTS (soporte hasta abr-2028) en vez de 6.1; siguiente salto: 6.2 LTS.
  - Decisión del dueño (2026-12-10): se valida **solo en local**; la imagen y el deploy se ven en el Bloque 5.
    ⚠️ Antes de ese deploy: BE-006 y BE-002 (el contenedor corre `makemigrations` al arrancar).
  - Done when: `check`/`test` pasan en local contra el Postgres local (BE-008).
  - Cerrada 2026-12-10 (pendiente de commit): `check`, `test` y `makemigrations --check` pasan en local.
- [x] **BE-008** Base de datos local de desarrollo y tests
  - Hoy no hay ninguna: sin PostgreSQL instalado en WSL, sin Docker, y `.env` apunta a la base de dev de la VM
    (IP pública, timeout desde WSL).
  - Hay un respaldo: `../backup_backups_db_compu_finder_dev_20250120_090001.sql` (pg_dump **14.15**, 28 MB):
    ~239 mil precios del 2024-10-26 al 2025-01-20, ~3.600 productos, marcas, categorías, tiendas, `django_migrations`
    y `auth_user` (hashes de contraseñas: no sacarlo de la máquina).
  - Pasos: instalar PostgreSQL en WSL → crear rol con `CREATEDB` y base `compufinder_dev` → restaurar el respaldo
    → `.env` local con `HOST=localhost` (lo edita el dueño) → `check`, `showmigrations`, `test`.
  - Hecho (2026-12-10): PostgreSQL 16.16 en WSL; rol = usuario de Linux con `CREATEDB`, sin contraseña (socket
    local, auth `peer`); base `compufinder_dev` restaurada sin las líneas `OWNER TO compu_finder`: 3.622 productos,
    238.833 precios y stocks, 196 marcas, 10 categorías, 3 tiendas. Django conecta (`showmigrations` OK).
  - Falta: el dueño actualiza `.env` (`DB_NAME=compufinder_dev`, `DB_USER=<usuario Linux>`, `DB_PASSWORD=`,
    `HOST=`, `PORT=5432`); verificar `manage.py test` con el primer test real (BE-005).
  - Done when: la API corre en local con datos del respaldo y `manage.py test` crea y borra `test_<db>`.
  - Cerrada 2026-12-10: `.env` apunta a la base local; `manage.py test` crea y borra `test_compufinder_dev`.
- [x] **BE-000** Repo preparado para agentes con specs: `CLAUDE.md`, `TASK.md`, `specs/_plantilla.md`,
  `.claude/` (permisos, reglas, `implementer`, `reviewer`, `/task`), `docs/infraestructura.md`, contrato B-xx
  verificado (2026-12-10) — pendiente de commit

---

## Cómo se actualiza este archivo

1. Al empezar una tarea: `[ ]` → `[~]`.
2. Al terminar: `[x]`, moverla a "Done" con fecha y hash del commit.
3. Tarea nueva: siguiente ID libre del bloque.
4. Al cerrar filas del contrato: completar Estado y Nombre real en `../compufinder-workspace/docs/contrato-api.md`.
