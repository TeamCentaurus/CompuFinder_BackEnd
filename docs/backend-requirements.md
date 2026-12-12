# CompuFinder — Lo que el frontend necesita del backend

> **Para qué sirve:** checklist para llevar al repo del backend (Django + Airflow) y verificar, punto por punto, si
> ya existe lo que el frontend necesita. Es el "contrato" pendiente entre los dos repos.
> **Creado:** 2026-12-10. **Fuentes:** `docs/frontend-architecture.md` (aprobado), `docs/interaction-map.md`
> (aprobado), `DESIGN.md` §5, §8 y §11.
> **Relacionado:** T-013 (capturar respuestas reales en `docs/api-samples/`), T-005/T-006 (cliente y tipos).

## Cómo usar este documento

1. En el repo del backend, revisar cada fila y completar la columna **Estado**:
   - `✅ existe` — ya está; anotar el nombre real (ruta, parámetro o campo) en **Nombre real**.
   - `🟡 parcial` — existe pero distinto (otro nombre, otro formato, falta algo); explicar en **Nombre real**.
   - `❌ falta` — hay que construirlo.
2. Los nombres de esta lista son **propuestas** del frontend. Si el backend ya usa otro nombre, gana el del backend:
   el frontend lo traduce en un solo lugar (`lib/api.ts` y `lib/search-params.ts`).
3. Guardar una respuesta real de cada endpoint en `docs/api-samples/<endpoint>.json` (recortada a 2–3 ítems) para
   T-013.
4. **Prioridad** = cuándo lo necesita el frontend: `Hito 2` (detalle), `Hito 3` (catálogo), `Hito 4` (home),
   `Hito 6` (deploy), `post-MVP`.

Todas las rutas son relativas a `API_URL` (red interna; Django no es público, A0).

---

## 0. Verificación del 2026-12-10 (rama `stageApi` del backend)

Hecha por Claude leyendo el código de `../CompuFinder_BackEnd` (sin ejecutar la API: el entorno local del backend
está roto, BE-004). Resultado (49 filas, B-01 a B-86 sin las post-MVP): **3 ✅, 15 🟡, 31 ❌** (detalle en cada fila). Backlog y specs del
backend: `../CompuFinder_BackEnd/TASK.md` (IDs `BE-0xx`).

Hallazgos que no tenían fila:

| ID | Hallazgo | Impacto en el front | Tarea backend |
| -- | -------- | ------------------- | ------------- |
| H-01 | ~~Todos los endpoints de `products/` exigen JWT~~ → **resuelto 2026-12-11**: todos los `GET` de `products/` responden sin auth (un token inválido se ignora); límite 100/min por IP (`429` + `Retry-After`) | El BFF lee el catálogo sin usuario | BE-010 ✅ |
| H-02 | Listas de taxonomía **sin paginar**: devuelven un array, no `{count, results}` | `lib/django-types.ts` y `lib/fixtures/taxonomy.ts` asumían `DrfPage` → ajustado | — |
| H-03 | Precios como `float` en `products-list` / `product-detail`, pero Decimal (texto) en `prices/` | El adaptador debe aceptar ambos hasta BE-020 | BE-020 |
| H-04 | Un `Product` = una publicación de una tienda (no hay agrupación por modelo) | La tabla "Dónde comprarlo" del detalle depende de BE-023 | BE-023 |
| H-05 | ~~Bug: `stock/?code=` devuelve precios~~ → corregido 2026-12-10: devuelve `code`, `stock`, `datetime_scraper` de `products_stock` (404 si no hay filas o falta `code`) | `stock/` ya se puede usar | BE-005 ✅ |
| H-06 | Seguridad: contraseña de PostgreSQL en el historial de git; base abierta a IPs domésticas | Ninguno directo; bloquea el deploy seguro | BE-001, BE-003 |

---

## 1. Endpoints que ya deberían existir (verificar forma y campos)

| ID | Endpoint | Qué verificar | Prioridad | Estado | Nombre real |
| -- | -------- | ------------- | --------- | ------ | ----------- |
| B-01 | `GET /api/v1/products/products-list/` | Acepta `offset`, `limit`, `category`, `brand`, `company`, `price_pen__gte`, `price_pen__lte`, `ordering`. Devuelve **`count`** total (paginación `LimitOffsetPagination`) | Hito 3 | 🟡 parcial | `products-list/`: `offset`/`limit` y `count` ✅; `category`/`brand`/`company` por **nombre exacto** (no slug); precio solo `price_usd_min`/`price_usd_max` (no `price_pen`); `ordering` solo `price_usd`. Exige JWT (H-01) |
| B-02 | `GET /api/v1/products/product-detail/:code` | Responde 404 si el código no existe (el front muestra su 404) | Hito 2 | ✅ existe | `product-detail/<code>` (sin `/` final), 404 si no existe. Exige JWT (H-01) |
| B-03 | `GET /api/v1/products/prices/?code=:code` | Historial de precios por fecha. ¿Acepta rango de fechas (`desde`/`hasta` o similar)? El gráfico pide 1 mes, 3 meses (default), 6 meses, 1 año, todo | Hito 2 | 🟡 parcial | `prices/?code=` ordenado por `datetime_scraper`; sin rango de fechas; **404** si no hay precios; campos `code`, `price_usd`, `price_pen` (Decimal texto), `discount`, `datetime_scraper`. Paginado solo si se pasa `limit` |
| B-04 | `GET /api/v1/products/category-list/?ordering=name` | Trae **slug** y **cantidad de productos** por categoría (chips del home, índice `/categorias`) | Hito 3–4 | ✅ existe | `category-list/` (lista simple, sin paginar): `id`, `name`, `slug`, `product_count`; `ordering=name\|-name\|product_count\|-product_count` (default `name`). Sin JWT. `product_count` cuenta todos, con o sin stock (BE-012, 2026-12-11) |
| B-05 | `GET /api/v1/products/brand-list/?ordering=name` | Trae **slug** (índice `/marcas`, `/marcas/[slug]`) | Hito 3 | ✅ existe | `brand-list/`: igual que B-04 (BE-012, 2026-12-11) |
| B-06 | `GET /api/v1/products/company-list/?ordering=name` | Trae **slug** y URL del sitio de cada tienda (`/acerca#tiendas`, filtro `tienda`) | Hito 3 | 🟡 parcial | `company-list/`: igual que B-04 (`slug` ✅); falta la URL del sitio de la tienda → columna `website` en spec aparte (D5 de la spec backend) |

### Campos que el frontend usa de un producto (lista y detalle)

| ID | Campo (propuesta) | Para qué | Prioridad | Estado | Nombre real |
| -- | ----------------- | -------- | --------- | ------ | ----------- |
| B-07 | `code` | URL `/productos/[code]` | Hito 2 | ✅ existe | `code` (PK, `max_length=50`; el serializer lo limita a 20) |
| B-08 | `name`, `category` (nombre + slug), `brand` (nombre + slug) | fila, breadcrumb, links | Hito 2 | 🟡 parcial | `name` ✅; `category` y `brand` llegan como **texto** (nombre), sin slug |
| B-09 | `image_url` | imagen (`next/image`) | Hito 2 | 🟡 parcial | `image`: URL de la tienda (no `image_url`, no bucket) |
| B-10 | `price_pen`, `price_usd` (si aplica) | `PriceTag` | Hito 2 | 🟡 parcial | `price_pen`, `price_usd` como **float** (`FloatField` en el serializer); `price_usd` siempre presente (no se sabe cuál es conversión) |
| B-11 | `in_stock` | "Agotado", orden de la tabla de tiendas | Hito 2 | 🟡 parcial | `stock` (entero, nullable); no hay `in_stock` booleano |
| B-12 | `store` / `company` (nombre + slug) y `offer_url` de la tienda | "Mejor precio hoy, en Tienda A" | Hito 2 | 🟡 parcial | `company` como texto y `link` (URL de la publicación); sin slug |
| B-13 | `discount` (%) | orden `descuento`, filtro "con descuento" | Hito 3 | 🟡 parcial | `discount` (Decimal; % o monto sin confirmar) + `discount_status` (bool) |
| B-14 | `created_at` (o equivalente) | orden "Más recientes" | Hito 3 | ❌ falta | `datetime_scraper` es el último scrape, no la fecha de alta |
| B-15 | `specs` (especificaciones) | pestaña "Especificaciones" del detalle | Hito 2 | ❌ falta | — |

---

## 2. Cambios en `products-list` (filtros, orden y búsqueda)

| ID | Cambio (propuesta) | Para qué (frontend) | Prioridad | Estado | Nombre real |
| -- | ------------------ | ------------------- | --------- | ------ | ----------- |
| B-20 | Búsqueda de texto: `search=<texto>` (nombre, marca, modelo) | `?q=`, sugerencias de búsqueda (I-S1, `/api/search`) | Hito 3 | 🟡 parcial | Endpoint aparte `product-name/?name=` (`icontains` sobre nombre); no en `products-list`, no busca marca |
| B-21 | Filtro "con stock": `in_stock=true` | I-C10 | Hito 3 | ❌ falta | — |
| B-22 | Filtro "con descuento": `has_discount=true` | I-C11 | Hito 3 | 🟡 parcial | Endpoint aparte `products-discount/?discount_status=true` |
| B-23 | Orden por mayor baja del día: `ordering=-price_drop` | orden por defecto del catálogo (I-C5), "Bajaron hoy" | Hito 3–4 | ❌ falta | — |
| B-24 | Orden por descuento: `ordering=-discount` | fallback de "Bajaron hoy", orden `descuento` | Hito 3 | ❌ falta | `ordering_fields` solo `price_usd` |
| B-25 | Orden por recientes: `ordering=-created_at` | orden `recientes` | Hito 3 | ❌ falta | — |
| B-26 | Orden por relevancia cuando hay `search` | orden por defecto con búsqueda | Hito 3 | ❌ falta | — |
| B-27 | Filtro "destacado / en oferta en la tienda": `is_featured=true` | home "¿La oferta es real?" (H-c) | Hito 4 | ❌ falta | — |
| B-28 | Filtro "en su mínimo de 90 días": `at_min_90d=true` | home "En su precio más bajo" (H-d) | Hito 4 | ❌ falta | — |
| B-29 | Filtros por **slug** (`category=laptops`, `brand=asus`, `company=tienda-a`) o por ID | las URLs del front usan slug | Hito 3 | ❌ falta | Filtros por `category__name` / `brand__name` / `company__name` exactos |
| B-30 | `limit` fijo de **24** por página aceptado | T-904 (24 por página) | Hito 3 | ✅ existe | `LimitOffsetPagination` acepta `limit=24` (sin `max_limit`: acepta cualquier tamaño) |

---

## 3. Campos nuevos (estadísticas y datos para el diseño v2)

| ID | Campo (propuesta) | Dónde | Para qué | Prioridad | Estado | Nombre real |
| -- | ----------------- | ----- | -------- | --------- | ------ | ----------- |
| B-40 | `price_min_90d`, `price_max_90d`, `price_avg_90d` | lista y detalle | `PriceVerdict` sin consultas extra (`DESIGN.md` §11.6) | Hito 2 | ❌ falta | Calculable desde `products_price` |
| B-41 | `price_change_1d` / `price_drop` (S/ vs. ayer) | lista | "↓ S/ 300 vs. ayer", "Bajaron hoy" | Hito 3–4 | ❌ falta | Calculable desde `products_price` |
| B-42 | Serie de ~30 precios diarios (`price_series_30d`) | lista (solo cuando se pide, p. ej. `?include=series`) | mini-gráfico `PriceSparkline` del home (H-b) | Hito 4 | ❌ falta | Dato existe en `products_price` |
| B-43 | Origen del precio por moneda (`store` o `fx`) y fuente del tipo de cambio | lista y detalle | `PriceTag` muestra si el US$ es de la tienda o conversión (`DESIGN.md` §11.6) | Hito 2 | ❌ falta | — |
| B-44 | `is_featured` (+ fecha en que se vio) por oferta | lista | H-c y "más populares" capa 1 (A3b) | Hito 4 | ❌ falta | — |
| B-45 | `first_seen_at` del historial | detalle | "Empezamos a seguir este precio el 12 oct" (< 7 días sin veredicto) | Hito 2 | ❌ falta | Derivable: `Min(price.datetime_scraper)` |

---

## 4. Endpoints nuevos para el MVP

| ID | Endpoint (propuesta) | Para qué | Prioridad | Estado | Nombre real |
| -- | -------------------- | -------- | --------- | ------ | ----------- |
| B-50 | **Agrupación por modelo:** el detalle devuelve un producto con **todas sus ofertas por tienda** (precio, stock, URL, `offer_id`) | tabla "Dónde comprarlo" (T-109), T-901 | Hito 2 | ❌ falta | Cada `Product` es la publicación de **una** tienda (`company` FK); no hay entidad "modelo" (BE-023 del backend) |
| B-51 | `GET /offers/:id` → URL de la tienda de esa oferta | `/ir/[offerId]` (A9b, T-110) | Hito 2 | 🟡 parcial | `product-detail` trae `link`; hoy "oferta" = "producto" |
| B-52 | `POST /offers/:id/click` (sin datos personales: fecha, oferta, tienda) | contar clics por tienda (A9b) | Hito 2 | ❌ falta | — |
| B-53 | `GET /scrape-status` → fecha y hora del último scrape terminado | "Precios revisados hoy a las 6:10 a. m." (navbar/footer/home) | Hito 1–2 | ✅ existe | `GET scrape-status/` → `{"finished_at": "2026-12-10T23:41:12.604806Z"}` (ISO UTC, puede traer microsegundos) o `{"finished_at": null}`; hoy = último `datetime_scraper` de `products_price` (BE-013) |
| B-54 | `GET /products/popular/?limit=100` (capas de A3b: destacados → clics → visitas → bajadas) | pre-generar los 100 detalles en el build | Hito 6 | ❌ falta | — |
| B-55 | *(opcional)* `POST /products/:code/view` | capa 3 de A3b (visitas) | Hito 6 | ❌ falta | — |
| B-56 | Productos parecidos: `products-list?category=…&exclude=<code>&limit=4` o endpoint propio | "Productos parecidos" (T-107) | Hito 2 | 🟡 parcial | `products-list?category=` existe; falta `exclude` |
| B-86 | `category-list` y `brand-list` devuelven **`featured_count`**: cuántos productos de esa categoría/marca marcó alguna tienda como destacado u oferta en el último scrape (usa B-44/B-60). Ordenable: `ordering=-featured_count` | menú "Categorías" (10) y footer (6 categorías, 6 marcas): `specs/layout.md` R10 | Hito 1–3 | ❌ falta | Necesita B-60; propuesta: no enviarlo hasta que exista (D3 de la spec backend) |

---

## 5. Scraper y Airflow

| ID | Cambio | Para qué | Prioridad | Estado | Notas |
| -- | ------ | -------- | --------- | ------ | ----- |
| B-60 | Capturar la marca "oferta / destacado" de cada tienda (sección de ofertas o etiqueta en el listado), por oferta y por día | B-44 | Hito 4 | ❌ falta | El DAG no captura destacados (revisado `funciones_xcom.py`) |
| B-61 | Descargar cada imagen y subirla a **S3** con clave estable (`products/<code>/<hash>.jpg`); guardar la URL | A9a, B-09 | Hito 2 (o transitorio con URL de la tienda) | ❌ falta | `image` guarda la URL de la tienda |
| B-62 | Tarea que calcula estadísticas de 90 días y la baja del día después de cargar precios | B-40, B-41 | Hito 2 | ❌ falta | — |
| B-63 | Tarea final del DAG: `POST <next>/api/revalidate` con header `x-revalidate-secret` y body `{"tags": ["catalog"]}` | invalidar la caché de Next (A2, T-505) | Hito 6 | ❌ falta | — |
| B-64 | Normalizar categorías, marcas y tiendas con **slug** estable | URLs del front | Hito 3 | ✅ existe | `slug` en `products_company`/`brand`/`category` (`SlugField` único, 120): trigger de PostgreSQL lo completa en los `INSERT` de Airflow; no cambia si cambia el `name`; choques → `-2`, `-3` (BE-011) |

---

## 6. Infraestructura (deploy)

| ID | Cambio | Para qué | Prioridad | Estado | Notas |
| -- | ------ | -------- | --------- | ------ | ----- |
| B-70 | Django sin puertos públicos: solo en la red interna de `docker compose` (nginx + Next + Django) | A0, A8b | Hito 6 | ❌ falta | `docker-compose.yaml` publica `8000:8000` |
| B-71 | Quitar CORS para el navegador (ya no hace falta con el BFF) | A1 | Hito 6 | ❌ falta | CORS activo con credenciales (`settings/dev.py`, `prod.py`) |
| B-72 | Admin de Django accesible solo por red interna o túnel | A0 | Hito 6 | ❌ falta | `/admin/` público vía nginx |
| B-73 | Bucket S3 (o del proveedor) para imágenes, con dominio fijo para `images.remotePatterns` | A9a | Hito 2–6 | ❌ falta | — |

---

## 7. Post-MVP (no verificar todavía; para tener el mapa completo)

| ID | Qué | Ref |
| -- | --- | --- |
| B-80 | Login con `django-allauth` headless (email + clave y Google), verificación de email, recuperar clave | A6b, `frontend-architecture.md` §8 |
| B-81 | `GET /me`, `DELETE /me` | §8.4 |
| B-82 | Alertas: `GET|POST /alerts/`, `DELETE /alerts/:id`; tarea de Airflow que evalúa alertas y manda emails | T-914 |
| B-83 | Reseñas: `GET|POST /products/:code/reviews/`, `POST /reviews/:id/report`, reglas anti-spam de 7 capas | A6c, A6d, T-912 |
| B-84 | Registro del consentimiento de cookies (cuando llegue el banner) | A5a |
| B-85 | Especificaciones estructuradas por categoría (socket, RAM, consumo, formatos) para el asistente con IA | A10, T-941 |

---

## Historial

- 2026-12-10: creado a pedido del dueño para verificar en el repo del backend.
- 2026-12-10: verificado contra el backend (`stageApi`): columnas Estado y Nombre real completas; §0 con hallazgos H-01–H-06.
- 2026-12-10: H-05 corregido en el backend (BE-005).
- 2026-12-11: Bloque 1 del backend (spec `catalogo-acceso-y-taxonomia`): H-01, B-04, B-05, B-53, B-64 ✅; B-06 🟡 (falta `website`).
