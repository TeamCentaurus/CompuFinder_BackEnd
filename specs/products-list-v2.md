# Spec: `products-list` y `product-detail` v2 (forma del producto, filtros, búsqueda y orden)

> **Estado:** `aprobada`
> **Tareas:** BE-020 (forma v2), BE-030 (búsqueda), BE-031 (`in_stock`, `has_discount`), BE-032 (slugs y
> `price_pen`), BE-033 (órdenes, parte), BE-034 (`max_limit`), BE-035 (`exclude`)
> **Contrato:** B-01, B-07–B-13, B-20–B-22, B-24, B-26, B-29, B-30, B-56 y H-03 de
> `../CompuFinder_FrontEnd/docs/backend-requirements.md`; tipo `RawProductListItem` de
> `../CompuFinder_FrontEnd/lib/django-types.ts`; traducción de parámetros en
> `../CompuFinder_FrontEnd/docs/frontend-architecture.md` (tabla de `orden`, `pagina`)
> **Fuentes:** `products/models.py`, `serializers.py`, `filters.py`, `views.py`; base local (2026-12-11)
> **Aprobada por:** el dueño, 2026-12-11 (D1–D7 y D2b con la recomendación de Claude)

---

## 1. Objetivo

Que el catálogo del front (`/categorias/[slug]`, `/marcas/[slug]`, búsqueda, filtros y orden) salga de **un solo
endpoint** (`products-list`) con los nombres y formatos que pide el contrato: precios exactos (Decimal), categoría,
marca y tienda con `slug`, stock como booleano y solo productos que la tienda sigue publicando.

## 2. Alcance

**Incluye:**

- Forma v2 del producto en `products-list` y `product-detail` (B-07–B-13).
- Filtros: `category`, `brand`, `company` por slug; `price_pen__gte/lte`; `in_stock`; `has_discount`; `search`;
  `exclude`.
- Órdenes: `price_pen`, `-price_pen`, `name`, `-discount`, y relevancia con `search`.
- Paginación: `limit` por defecto 24, `max_limit` 100.
- Productos **no vigentes** fuera de la lista por defecto (R3).

**No incluye** (y dónde se resuelve):

- `-price_drop`, `-created_at`, estadísticas de 90 días, `first_seen_at`: `specs/estadisticas-precio.md` (agrega
  campos y órdenes a esta misma lista).
- `offers`, `stores_with_stock`, `canonical_code`: `specs/producto-agrupado.md`.
- `image_url` desde un bucket (B-61, B-73): BE-027. Aquí `image_url` es la URL de la tienda.
- Origen del precio `store`/`fx` (B-43): BE-025, necesita dato del scraper.
- `is_featured`, `at_min_90d`, serie de 30 días (B-27, B-28, B-42): Bloque 4.
- Especificaciones (B-15): BE-043.

## 3. Contrato de datos

Sin cambios de modelo, salvo la extensión `pg_trgm` y un índice si se aprueba D4.

### `GET /api/v1/products/products-list/`

```http
GET /api/v1/products/products-list/?category=tarjetas-de-video&brand=asus&price_pen__gte=1000&price_pen__lte=3000&in_stock=true&ordering=price_pen&limit=24&offset=0
```

```json
{
  "count": 37,
  "next": "…?limit=24&offset=24…",
  "previous": null,
  "results": [
    {
      "code": "018025001",
      "name": "Tarjeta De Video Asus Rtx 4070 Rog Strix Gaming 12gb …",
      "category": { "name": "Tarjeta de Video", "slug": "tarjeta-de-video" },
      "brand": { "name": "ASUS", "slug": "asus" },
      "company": { "name": "Impacto", "slug": "impacto" },
      "image_url": "https://…",
      "offer_url": "https://…",
      "price_pen": "3066.11",
      "price_usd": "809.00",
      "discount_pct": null,
      "in_stock": true,
      "stock": 1,
      "is_current": true,
      "datetime_scraper": "2025-01-20T05:00:02.002712Z"
    }
  ]
}
```

### `GET /api/v1/products/product-detail/<code>`

Mismo objeto que un ítem de la lista (más lo que agreguen `producto-agrupado` y `estadisticas-precio`). Responde
también para productos **no vigentes** (`is_current: false`).

### Parámetros

| Parámetro | Valores | Fila |
| --------- | ------- | ---- |
| `category`, `brand`, `company` | slug; varios separados por coma (`brand=asus,msi`) | B-29 |
| `price_pen__gte`, `price_pen__lte` | decimal (`1000`, `1499.90`) | B-01 |
| `in_stock` | `true` / `false` | B-21 |
| `has_discount` | `true` / `false` | B-22 |
| `search` | texto, 2 a 100 caracteres | B-20 |
| `exclude` | `code`; varios separados por coma | B-56 |
| `include_stale` | `true` (incluye no vigentes; uso interno) | — |
| `ordering` | `price_pen`, `-price_pen`, `name`, `-name`, `-discount` | B-24 |
| `limit`, `offset` | `limit` 1–100, por defecto 24 | B-30 |

## 4. Reglas

- **R1. Precios como Decimal.** `price_pen` y `price_usd` se serializan como texto con 2 decimales (`"3066.11"`),
  igual que hoy en `prices/` (cierra H-03). Nunca `float`.
- **R2. Objetos de taxonomía.** `category`, `brand` y `company` son `{name, slug}`.
- **R3. Vigencia.** Un producto es **vigente** (`is_current: true`) si su `datetime_scraper` está a menos de
  **20 horas** ❓ D2 del `datetime_scraper` más reciente **de su tienda**. Airflow nunca borra productos: hoy el 20 %
  de las filas (727 de 3.622) son publicaciones que la tienda ya no muestra, con precio y stock viejos. La lista
  solo trae vigentes, salvo `include_stale=true`.
- **R4. Stock.** `in_stock = is_current AND stock > 0`. `stock` se sigue enviando (entero o `null`).
  Un `stock` `null` cuenta como sin stock ❓ D3.
- **R5. Descuento.** En la base, `discount` es una fracción negativa (`-0.14` = 14 % menos; rango visto −0,63 a
  −0,02). Se expone `discount_pct` = `round(-discount × 100)` como entero positivo (`14`), o `null` si
  `discount_status` no es `true`. ❓ D5.
- **R6. `has_discount=true`** = `discount_status = true` y `discount < 0`. `false` = el resto.
- **R7. Filtros por slug.** Comparación exacta con el `slug`; varios valores = cualquiera de ellos (OR). Un slug que
  no existe devuelve `count: 0` (no `400`).
- **R8. Rango de precio.** `price_pen__gte` y `__lte` inclusivos, sobre el `price_pen` actual del producto.
- **R9. Búsqueda.** El texto se separa en palabras; **cada palabra** debe aparecer (sin distinguir mayúsculas ni
  tildes ❓ D4) en el nombre del producto **o** en el nombre de la marca. `rtx 4070 asus` encuentra
  `Tarjeta De Video Asus Rtx 4070 …`.
- **R10. Relevancia.** Con `search` y sin `ordering`, el orden es por similitud del nombre con el texto
  (`pg_trgm`, `similarity` descendente), luego `price_pen` ascendente ❓ D4.
- **R11. Orden por defecto.** Sin `search` ni `ordering`: `price_pen` ascendente. Cuando exista
  `estadisticas-precio`, el front pedirá `-price_drop` explícitamente.
- **R12. Desempate.** Todo orden agrega `code` al final, para que la paginación sea estable.
- **R13. `-discount`** ordena por `discount_pct` descendente; los que no tienen descuento van al final.
- **R14. `exclude`.** Quita esos `code` del resultado (para "Productos parecidos":
  `?category=…&exclude=<code>&limit=4`).
- **R15. Paginación.** `LimitOffsetPagination` con `default_limit = 24` y `max_limit = 100`; un `limit` mayor se
  recorta a 100.
- **R16. Compatibilidad.** ❓ D1. Cambian de tipo `category`, `brand`, `company` (texto → objeto) y los precios
  (número → texto), y `image`/`link`/`discount` pasan a `image_url`/`offer_url`/`discount_pct`.
- **R17.** `products-discount/` y `product-name/` siguen funcionando sin cambios hasta que el front deje de usarlos
  ❓ D6.

## 5. Escenarios

- **E1.** Dado un producto con `price_pen = 3066.11`, cuando `GET products-list/`, entonces el ítem trae
  `"price_pen": "3066.11"` (texto).
- **E2.** Dado un producto de la categoría `Tarjeta de Video` (slug `tarjeta-de-video`), cuando
  `GET products-list/?category=tarjeta-de-video`, entonces aparece, con `category = {name, slug}`.
- **E3.** Dado productos de las marcas `asus`, `msi` y `gigabyte`, cuando `?brand=asus,msi`, entonces aparecen los
  de asus y msi y no los de gigabyte.
- **E4.** Dado productos de S/ 999,99, 1.000, 3.000 y 3.000,01, cuando `?price_pen__gte=1000&price_pen__lte=3000`,
  entonces aparecen solo los de 1.000 y 3.000.
- **E5.** Dado un producto vigente con `stock = 0` y otro con `stock = 5`, cuando `?in_stock=true`, entonces solo
  aparece el de stock 5 y trae `in_stock: true`.
- **E6.** Dado un producto con `discount_status = true` y `discount = -0.14`, cuando `?has_discount=true`, entonces
  aparece con `discount_pct: 14`.
- **E7.** Dado `Tarjeta De Video Asus Rtx 4070 …` (marca ASUS) y `Monitor Lg 24 …`, cuando
  `?search=rtx 4070 asus`, entonces aparece solo la tarjeta.
- **E8.** Dado `Monitor Samsung …` cuya marca es `SAMSUNG`, cuando `?search=samsung`, entonces aparece (busca en
  marca, R9).
- **E9.** Dado dos productos que coinciden con `search`, uno cuyo nombre se parece más al texto, cuando `?search=…`
  sin `ordering`, entonces el más parecido va primero (R10).
- **E10.** Dado 3 productos de la misma categoría, cuando `?category=…&exclude=<code del primero>`, entonces trae
  los otros 2.
- **E11.** Dado 30 productos, cuando `GET products-list/` sin `limit`, entonces trae 24 y `count = 30`; con
  `?limit=500` trae como máximo 100.
- **E12.** Dado un producto de una tienda cuyo último scrape fue el 2025-01-20 00:00 y el producto se vio por
  última vez el 2025-01-10, cuando `GET products-list/`, entonces no aparece; con `?include_stale=true` aparece con
  `is_current: false` e `in_stock: false`.
- **E13.** Dado ese mismo producto no vigente, cuando `GET product-detail/<code>`, entonces `200` con
  `is_current: false`.
- **E14.** Dado productos con `discount_pct` 30, 10 y sin descuento, cuando `?ordering=-discount`, entonces el orden
  es 30, 10, sin descuento.
- **E15.** Dado dos productos con el mismo `price_pen`, cuando `?ordering=price_pen`, entonces el de `code` menor va
  primero (R12).

## 6. Casos borde

- **B1.** `?category=no-existe` → `200` con `count: 0`.
- **B2.** `?price_pen__gte=abc` → `400` con el error del campo.
- **B3.** `?search=a` (1 carácter) → `400` ❓ D4; `?search=` vacío → se ignora el filtro.
- **B4.** `?ordering=price_usd` (campo no permitido) → se ignora y se usa el orden por defecto (comportamiento de
  `OrderingFilter`).
- **B5.** Producto con `image = NULL` o `link = NULL` → `image_url: null` / `offer_url: null`.
- **B6.** Producto con `discount_status = true` y `discount = NULL` → `discount_pct: null`.
- **B7.** Tienda sin productos (recién creada) → no afecta la vigencia de las demás (R3 es por tienda).
- **B8.** `?in_stock=talvez` → `400`.

## 7. Rendimiento y seguridad

- Una consulta para la página y una para `count`: `select_related('category', 'brand', 'company')`; la vigencia con
  un `Subquery` del máximo por tienda (3 tiendas).
- Búsqueda: índice GIN trigram sobre `products_product.name` (y `products_brand.name`) si se aprueba D4. Crear el
  índice en una tabla que escribe Airflow es seguro (no cambia columnas).
- Los parámetros pasan por `django-filter` (validación de tipos), nunca SQL armado a mano.
- Público con `PublicCatalogMixin` (throttling 100/min por IP).

## 8. Criterios de aceptación

- [ ] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa.
- [ ] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [ ] Las migraciones no rompen los `INSERT` de Airflow (solo extensión e índices).
- [ ] Filas B-01, B-07–B-13, B-20–B-22, B-24, B-26, B-29, B-30, B-56 y H-03 actualizadas; aviso al front para
  `lib/django-types.ts` y `lib/fixtures/`.

## 9. Decisiones abiertas

- ❓ **D1. ¿Cambio en el lugar o endpoint nuevo?** La regla del repo dice "renombrar = agregar el nuevo y quitar el
  viejo después". *Recomendación:* **cambio en el lugar** de `products-list` y `product-detail`: el único consumidor
  es el front y su adaptador (T-005) todavía no existe; `RawProductListItem` ya describe la forma v2. Mantener campos
  viejos duplicados (`category` texto + `category_obj`) ensuciaría el contrato para siempre. Avisar al front al
  cerrar.
- ❓ **D2. Ventana de vigencia (R3).** *Recomendación:* 20 horas desde el último scrape de la tienda. El DAG corre
  una vez al día y cada tienda escribe su lote con la misma hora; 20 h tolera un retraso del DAG sin dar por muerto
  un producto. Alternativa: "mismo día en hora de Lima" (falla si el DAG cruza la medianoche). Verificado: cada
  tienda escribe todo su lote con una sola hora por día. Efecto secundario: si el scrape de **una tienda entera**
  falla (Impacto no tiene datos del 2025-01-15), sus productos siguen vigentes con los datos del día anterior; para
  ocultarlos haría falta comparar con el último scrape global (D2b, *recomendación:* no en el MVP).
- ❓ **D3. `stock = NULL`.** *Recomendación:* sin stock. Hoy no hay nulos en la base, pero el modelo lo permite.
- ❓ **D4. Búsqueda.** (a) `icontains` por palabra (simple, sin relevancia real); (b) `pg_trgm`: `icontains` para
  filtrar + `similarity` para ordenar + índice GIN; (c) `unaccent` además, para que `refrigeracion` encuentre
  `REFRIGERACIÓN`. *Recomendación:* **(b) + (c)**: ambas extensiones vienen con PostgreSQL 16 (y 14 en la VM) y son
  *trusted*, el dueño de la base puede crearlas en una migración. Mínimo 2 caracteres.
- ❓ **D5. Descuento.** El contrato pide `discount (%)`. *Recomendación:* exponer `discount_pct` entero positivo y no
  el `discount` crudo (fracción negativa); confirmar con el front que el signo y la escala sirven al orden
  `descuento` y al filtro "con descuento".
- ❓ **D6. `products-discount/` y `product-name/`.** *Recomendación:* dejarlos como están (forma vieja) y marcarlos
  obsoletos; quitarlos cuando el front use `has_discount` y `search` (tarea de limpieza).
- ❓ **D7. Orden por defecto.** El front quiere `mayor-baja` (`-price_drop`) por defecto, que depende de
  `estadisticas-precio`. *Recomendación:* el backend mantiene `price_pen` por defecto y el front pide siempre el
  orden explícito.

## 9b. Enmienda: moneda principal US$

Decisión del dueño (2026-12-12): **la moneda principal es el US$**. Las tiendas fijan el precio en dólares y los soles son su conversión con su tipo de cambio; analizar en soles mezcla movimientos del tipo de cambio con cambios reales de precio. El análisis (estadísticas, cambio del día, mínimo, "bajaron hoy") se hace en US$; el front muestra US$ como principal y S/ como conversión informativa.

Reglas que cambian (cuando se implemente):

- **R8'.** Filtros de precio también por `price_usd__gte` / `price_usd__lte` (C2).
- **R11'.** Orden por defecto `price_usd`; `ordering` acepta `price_usd`, `-price_usd` (C2).
- Los campos `price_usd` y `price_pen` siguen iguales (los dos los publica la tienda).

## 10. Historial

- 2026-12-11: borrador inicial.
- 2026-12-11: aprobada por el dueño (D1–D7 y D2b con la recomendación).
- 2026-12-12: enmienda "moneda principal US$" (§9b), por decisión del dueño; detalles C1–C3 por confirmar.
