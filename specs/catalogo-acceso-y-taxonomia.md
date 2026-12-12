# Spec: acceso al catálogo, taxonomía con slugs y estado del scrape

> **Estado:** `aprobada`
> **Tareas:** BE-010 (acceso), BE-011 (slugs), BE-012 (listas de taxonomía), BE-013 (estado del scrape)
> **Contrato:** B-04, B-05, B-06, B-53, B-64, B-86 y el hallazgo H-01 (acceso) de
> `../CompuFinder_FrontEnd/docs/backend-requirements.md`
> **Fuentes:** `products/models.py`, `views.py`, `serializers.py`, `urls.py`; `settings/base.py`;
> `../CompuFinder_scraping/airflow/plugins/helpers/funciones_xcom.py` (cómo escribe Airflow);
> spec del front `../CompuFinder_FrontEnd/specs/layout.md` (§3, R10, R14)
> **Aprobada por:** el dueño, 2026-12-10 (D1–D6 con la recomendación de Claude)

---

## 1. Objetivo

Que el servidor del frontend (Next, patrón BFF) pueda leer el catálogo **sin login** y armar el navbar y el footer:
categorías y marcas con **slug** para sus URLs (`/categorias/laptops`), ordenadas por relevancia, y la fecha del
**último scrape** ("Precios revisados hoy a las 6:10 a. m."). Es lo mínimo para el Hito 1 del front.

## 2. Alcance

**Incluye:**

- Quitar el requisito de JWT a los endpoints `GET` de `products/` (H-01).
- Columna `slug` en `Company`, `Brand` y `Category`, completada también cuando Airflow inserta filas nuevas (B-64).
- `category-list`, `brand-list` y `company-list` devuelven `slug` y `product_count` (B-04, B-05, B-06).
- Endpoint nuevo `scrape-status` (B-53).

**No incluye** (y dónde se resuelve):

- `featured_count` (B-86): necesita que el scraper capture "destacado/oferta" (B-60, B-44), que no existe. Ver D3.
- Filtrar `products-list` por slug (B-29), precios como Decimal (B-10), búsqueda (B-20): spec siguiente
  (`specs/products-list-v2.md`).
- URL del sitio de cada tienda (parte de B-06): no hay dato en el modelo; ver D5.
- Cerrar el puerto público de Django, CORS y admin (B-70–B-72): `docs/infraestructura.md`, tarea BE-003.

## 3. Contrato de datos

### Modelo y migraciones

```python
class Company(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, null=True, blank=True)  # nuevo

class Brand(models.Model):      # igual: slug nuevo
class Category(models.Model):   # igual: slug nuevo
```

- `null=True` a nivel de base: los `INSERT` de Airflow (`INSERT INTO products_brand (name) VALUES …`) siguen
  funcionando sin cambios.
- Migración de datos: llena `slug` de las filas existentes (R4).
- Trigger de PostgreSQL (migración `RunSQL`, con `reverse_sql`): `BEFORE INSERT OR UPDATE OF name` completa `slug`
  si viene `NULL` (R5). Ver D2.

### Respuestas

`GET /api/v1/products/category-list/?ordering=name` (lista simple, sin paginar, como hoy):

```json
[
  { "id": 7, "name": "Tarjetas de video", "slug": "tarjetas-de-video", "product_count": 245 }
]
```

`brand-list` y `company-list`: misma forma (`id`, `name`, `slug`, `product_count`).

`GET /api/v1/products/scrape-status/`:

```json
{ "finished_at": "2026-12-10T23:41:12Z" }
```

Sin datos de scrape: `{ "finished_at": null }` con `200`.

## 4. Reglas

- **R1.** ✅ D1. Los endpoints `GET` de `products/` (`products-list`, `products-discount`, `product-detail`,
  `product-name`, `prices`, `stock`, `company-list`, `brand-list`, `category-list`, `scrape-status`) responden
  **sin autenticación**. Un token válido, si llega, no cambia la respuesta. Los endpoints de `jwt_auth` no cambian.
- **R2.** Mientras Django tenga puerto público (hasta BE-003), esos endpoints usan `AnonRateThrottle` con el límite
  de D1.
- **R3.** `slug` = nombre en minúsculas, sin tildes ni diéresis (`á→a`, `ñ→n`, `ü→u`), con todo carácter que no sea
  `a-z` o `0-9` reemplazado por `-`, sin `-` repetidos ni al inicio o al final. Ej.: "Tarjetas de Video" →
  `tarjetas-de-video`; "Teclados & Mouse" → `teclados-mouse`; "Cámaras Web" → `camaras-web`.
- **R4.** Migración de datos: aplica R3 a cada fila existente; si el slug ya existe en esa tabla, agrega `-2`, `-3`…
  en orden de `id`. Es idempotente (no toca filas que ya tienen slug).
- **R5.** Filas nuevas o renombradas por Airflow: el trigger aplica R3 cuando `slug` es `NULL` (o cuando cambia
  `name` y el slug no fue editado a mano, ver D2); ante choque, sufijo como R4.
- **R6.** Una vez creado, el slug **no cambia** solo porque cambie el `name` (los links del front quedarían rotos).
  Ver D2.
- **R7.** `product_count` = cantidad de `Product` de esa categoría / marca / tienda, calculada con `annotate(Count)`
  en la misma consulta (sin N+1). Cuenta todos los productos, con o sin stock (D4).
- **R8.** Las listas aceptan `ordering` por `name`, `-name`, `product_count`, `-product_count`. Por defecto `name`.
- **R9.** `scrape-status.finished_at` = el `datetime_scraper` más reciente de `products_price` (cada scrape inserta
  un precio por producto), en ISO 8601 UTC. Ver D6.

## 5. Escenarios

- **E1.** Dado un cliente sin token, cuando pide `GET /api/v1/products/category-list/`, entonces responde `200`.
- **E2.** Dado un cliente sin token, cuando pide `GET /api/v1/products/product-detail/<code existente>`, entonces
  responde `200`; con un código inexistente, `404`.
- **E3.** Dado un token inválido o vencido en el header, cuando pide un endpoint de R1, entonces responde `200`
  igual (no `401`).
- **E4.** Dadas las categorías "Laptops" (3 productos) y "Tarjetas de video" (0 productos), cuando se pide
  `category-list/?ordering=name`, entonces devuelve ambas, en ese orden, con `slug` y `product_count` 3 y 0.
- **E5.** Dado `?ordering=-product_count`, entonces la de más productos va primero.
- **E6.** Dado un `INSERT INTO products_brand (name) VALUES ('Cooler Master')` por SQL (como Airflow), cuando se lee
  la fila, entonces `slug = 'cooler-master'`.
- **E7.** Dada una marca existente con slug `asus`, cuando se inserta por SQL "Asus" (otro nombre que da el mismo
  slug), entonces la nueva queda con `asus-2`.
- **E8.** Dada la migración de datos sobre "Cámaras Web" y "Teclados & Mouse", entonces quedan `camaras-web` y
  `teclados-mouse`.
- **E9.** Dados precios con `datetime_scraper` 9 dic 23:40 y 10 dic 23:41 (UTC), cuando se pide `scrape-status/`,
  entonces `finished_at = "2026-12-10T23:41:00Z"` (o con segundos, según el dato).
- **E10.** Dado `category-list` con 12 categorías, entonces la vista hace un número **constante** de consultas
  (no crece con las filas): `assertNumQueries`.

## 6. Casos borde

- **B1.** Nombre que queda vacío tras R3 (p. ej. "®™"): slug `sin-nombre`, con sufijo si choca.
- **B2.** Nombre muy largo (100 caracteres con tildes): el slug cabe en 120.
- **B3.** `ordering` con un campo no permitido (`?ordering=id`): se ignora y usa el orden por defecto (comportamiento
  estándar de DRF).
- **B4.** Sin filas en `products_price`: `scrape-status` → `{ "finished_at": null }`, `200`.
- **B5.** Más de 100 peticiones por minuto desde una misma IP sin token (R2): `429` con `Retry-After`.
- **B6.** Migración hacia atrás (`migrate products <anterior>`): elimina trigger y columna sin error.

## 7. Rendimiento y seguridad

- Listas: 1 consulta (`annotate`). `scrape-status`: 1 consulta (`aggregate(Max)`) sobre `price_datetime_scraper_index`.
- Sin datos personales en ninguna respuesta. Solo `GET`.
- R1 abre lectura pública **mientras** Django tenga puerto público: aceptable porque es el mismo dato que la web
  muestra a todos; se protege con R2 y, al cerrar el puerto (BE-003), solo lo verá el servidor de Next.

## 8. Criterios de aceptación

- [x] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa (`APITestCase`; E6–E7 con
      `connection.cursor()` para simular el SQL de Airflow).
- [x] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [x] Las migraciones no rompen los `INSERT` de Airflow (columna nullable + trigger).
- [x] Filas B-04, B-05, B-06, B-53, B-64 actualizadas en el contrato; el front ajusta `lib/django-types.ts` (listas
      sin paginar, `product_count`).

## 9. Decisiones (aprobadas 2026-12-10: en todas se eligió la recomendación)

- ✅ **D1. Acceso sin JWT.** Hoy todo `products/` exige JWT (`IsAuthenticated` + cookie), pero el catálogo del front
  es público y su servidor no tiene usuario. Opciones: (a) `AllowAny` en los `GET` + throttling mientras haya
  puerto público; (b) un token de servicio fijo para el servidor de Next. *Recomendación:* (a), con
  `AnonRateThrottle` de **100/min por IP**. Es el mismo dato que la web muestra; (b) agrega un secreto que rotar y
  no protege nada que la web no exponga. Confirmar también que **nadie más** consume hoy la API con JWT (el front
  anterior en React+Vite usaba auto-login; queda reemplazado).
- ✅ **D2. Cómo se llena el slug de filas que inserta Airflow.** Opciones: (a) trigger en PostgreSQL (esta spec);
  (b) que el DAG calcule el slug al insertar (cambio en `CompuFinder_scraping`); (c) un comando
  `manage.py fill_slugs` como paso final del DAG. *Recomendación:* (a): no toca Airflow y no deja filas sin slug ni
  un segundo. Se implementa sin la extensión `unaccent` (usa `translate()`), porque crear extensiones exige
  superusuario. Si cambia `name`, el slug **no** cambia (R6).
- ✅ **D3. `featured_count` (B-86).** No hay dato de "destacado/oferta" (falta B-60 en el scraper). Opciones:
  (a) no enviarlo hasta que exista; (b) enviarlo en `0`. *Recomendación:* (a). El front ya maneja la falta: ordena
  A–Z (spec de layout, B5) y su orden por destacados entra cuando exista B-60.
- ✅ **D4. ¿`product_count` cuenta productos sin stock?** *Recomendación:* sí, todos (es "productos en el catálogo",
  y el front no muestra el número en el MVP salvo en `/categorias`). Si se quiere "con stock", se agrega después
  `in_stock_count`.
- ✅ **D5. URL del sitio de cada tienda (B-06).** No existe en `Company`. *Recomendación:* columna `website`
  (nullable) en una spec aparte, cargada a mano por admin (son ~9 tiendas); no bloquea el Hito 1.
- ✅ **D6. Qué es "último scrape terminado".** No hay una tabla de ejecuciones; R9 usa el último `datetime_scraper`
  de `products_price`, que marca cuándo se scrapeó, no cuándo **terminó** de cargar. Diferencia esperada: minutos.
  *Recomendación:* aceptarlo para el MVP; cuando se haga el webhook (B-63), Airflow registra la ejecución en una
  tabla `scrape_run` y `scrape-status` pasa a leerla sin cambiar la respuesta.

## 10. Historial

- 2026-12-10: borrador inicial (Claude), desde la verificación del contrato B-xx contra el código de `stageApi`.
- 2026-12-10: aprobada por el dueño; D1–D6 resueltas con la recomendación. D1: el dueño no indicó otros consumidores con JWT.
- 2026-12-11: implementada (BE-010–BE-013): 20 tests citan E1–E10, B1–B6 y R3/R6; migraciones 0002–0003 aplicadas solo en la base local. Pendiente: aplicarlas en la VM (Bloque 5).
