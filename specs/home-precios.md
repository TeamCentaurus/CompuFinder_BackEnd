# Spec: datos de precio para el home (mínimo de 90 días, serie de 30 días, origen del precio)

> **Estado:** `borrador`
> **Tareas:** BE-041 (`at_min_90d`), BE-042 (serie de 30 días), BE-025 (origen del precio)
> **Contrato:** B-28, B-42, B-43 de `../CompuFinder_FrontEnd/docs/backend-requirements.md`; secciones H-b y H-d de
> `../CompuFinder_FrontEnd/DESIGN.md` §11 y `docs/interaction-map.md`; R2c–R2f y R3–R8 de
> `../CompuFinder_FrontEnd/specs/componentes-precio.md`; tipos `PriceSource` y `ProductSummary` de
> `../CompuFinder_FrontEnd/lib/types.ts`
> **Fuentes:** `products/catalog.py`, `filters.py`, `serializers.py`; vista `products_pricestats`
> (`specs/estadisticas-precio.md`); base local (análisis del 2026-12-12)
> **Aprobada por:** (vacío mientras sea borrador)

---

## 0. Datos (2026-12-12, base local)

- **Origen del precio:** las 3 tiendas publican US$ y S/ en la página, y el scraper lee los dos. El precio lo fijan
  en US$ y los soles son su conversión con su propio tipo de cambio (3,75–3,84): en los días con cambio, el 93–97 %
  de las veces cambió solo el monto en soles. Para la regla R2d del front ("si la tienda publica **ambas** monedas,
  las dos son `store`"), hoy todo es `store`.
- **En su mínimo de 90 días:** de 2.895 productos vigentes, 370 tienen precio ≤ mínimo; 296 si además se exige lo
  mismo que el veredicto del front (el precio varió en la ventana y hay 7 días o más de historial). Parte de esas
  bajas vienen solo del tipo de cambio (ver D3).
- `Product.price_pen` coincide en los 3.622 productos con el último registro de `products_price`.

## 1. Objetivo

Que el home pueda armar "Bajaron hoy" con un minigráfico de 30 días (H-b) y "En su precio más bajo" (H-d) con una
sola petición por sección, y que `PriceTag` sepa si cada monto lo publica la tienda o es una conversión (`≈`).

## 2. Alcance

**Incluye:**

- Filtro `at_min_90d=true` y campo `at_min_90d` en `products-list` y `product-detail` (B-28).
- Orden `-below_avg` ("más lejos de su promedio"), para elegir qué productos mostrar en H-d (D4).
- `?include=series` en `products-list` agrega `price_series_30d` (B-42).
- Campos `price_pen_source` y `price_usd_source` en lista, detalle y `offers` (B-43).

**No incluye** (y dónde se resuelve):

- "¿La oferta es real?" (H-c), `is_featured`, `featured_count` (B-27, B-44, B-60, B-86): BE-040, necesita el
  scraper.
- La fuente del tipo de cambio (segunda parte de B-43): no aplica mientras ningún monto sea `fx` (D2).
- Ignorar en "Bajaron hoy" las bajas que son solo tipo de cambio: ver D3.

## 3. Contrato de datos

Sin cambios de modelo ni migraciones: todo sale de la vista `products_pricestats`, de `products_price` y de reglas
fijas.

### Campos nuevos en un producto (lista y detalle)

```json
{
  "code": "018295001",
  "price_pen": "1019.51",
  "price_usd": "268.30",
  "price_pen_source": "store",
  "price_usd_source": "store",
  "at_min_90d": false
}
```

Cada elemento de `offers` (detalle) agrega también `price_pen_source` y `price_usd_source`.

### `GET /api/v1/products/products-list/?ordering=-price_drop&limit=8&include=series`

Cada ítem agrega:

```json
{
  "price_series_30d": [
    { "date": "2024-12-22", "price_pen": "1049.00" },
    { "date": "2025-01-20", "price_pen": "1019.51" }
  ]
}
```

Sin `include=series`, el campo no se envía.

### `GET /api/v1/products/products-list/?at_min_90d=true&ordering=-below_avg&limit=6`

Productos que hoy están en su mínimo de 90 días, los que más bajaron respecto de su promedio primero.

## 4. Reglas

- **R1. `at_min_90d`** es `true` si el producto es vigente (`is_current`), `price_pen <= price_min_90d`,
  `price_max_90d > price_min_90d` y `price_days_90d >= 7`. Si no, `false` (también sin estadísticas). Es la misma
  condición que el veredicto "best" del front (`lib/price-verdict.ts`: R3 con las exclusiones de R8). ❓ D1.
- **R2. Filtro `at_min_90d=true|false`** usa R1. Otro valor → `400`.
- **R3. Orden `below_avg`.** `below_avg_pct = (price_avg_90d − price_pen) / price_avg_90d`. `ordering=-below_avg`:
  mayor primero; sin estadísticas al final. Desempate por `code`. ❓ D4.
- **R4. Serie de 30 días.** Con `include=series`, `price_series_30d` tiene un punto por día (último precio del día,
  hora de Lima, igual que `prices/`) en los 30 días que terminan en el **último día con scrape** (el mismo ancla que
  la ventana de 90 días), ordenado por fecha ascendente. Los días sin dato se omiten (no se rellenan). Lista vacía si
  no hay precios en esa ventana.
- **R5. Límite con serie.** Con `include=series`, `limit` como máximo **24** (si se pide más, se recorta a 24). ❓ D5.
- **R6. `include`** acepta solo `series`; otro valor se ignora.
- **R7. Origen del precio.** `price_pen_source` y `price_usd_source` valen `"store"` para todas las tiendas
  actuales (§0). Si un monto es `null`, su origen también es `null`. ❓ D2.

## 5. Escenarios

- **E1.** Dado un producto vigente con precios diarios 120, 110, 100… hasta 100 hoy (8 días, mínimo 100, máximo
  120), cuando `GET products-list/?at_min_90d=true`, entonces aparece con `at_min_90d: true`.
- **E2.** Dado un producto cuyo precio nunca cambió en 30 días, cuando `?at_min_90d=true`, entonces no aparece
  (`price_max_90d = price_min_90d`).
- **E3.** Dado un producto en su mínimo pero con solo 5 días de historial, cuando `?at_min_90d=true`, entonces no
  aparece.
- **E4.** Dado un producto con mínimo 90 y precio hoy 95, cuando `GET product-detail/<code>`, entonces
  `at_min_90d: false`.
- **E5.** Dado dos productos en su mínimo, uno 20 % bajo su promedio y otro 5 %, cuando
  `?at_min_90d=true&ordering=-below_avg`, entonces el del 20 % va primero.
- **E6.** Dado un producto con precios en 40 días distintos, cuando `?include=series`, entonces `price_series_30d`
  tiene solo los días dentro de los últimos 30 (hasta el último día con scrape), en orden ascendente, y cada punto es
  `{date, price_pen}` con `price_pen` en texto.
- **E7.** Dado un día con dos registros (00:05 → 100, 00:30 → 95), cuando `?include=series`, entonces ese día vale
  95.
- **E8.** Dado `?include=series&limit=50`, cuando se pide la lista, entonces trae como máximo 24 ítems.
- **E9.** Dado una lista de 24 productos, cuando `?include=series`, entonces las series llegan con **una** consulta
  extra en total (no una por producto).
- **E10.** Dado cualquier producto, cuando `GET products-list/` o `product-detail/<code>`, entonces
  `price_pen_source = "store"` y `price_usd_source = "store"`; en `offers` también.
- **E11.** Dado `GET products-list/` sin `include`, entonces los ítems no tienen la clave `price_series_30d`.

## 6. Casos borde

- **B1.** `?at_min_90d=talvez` → `400`.
- **B2.** Producto sin fila de estadísticas → `at_min_90d: false`; con `include=series`, `price_series_30d: []`.
- **B3.** Producto no vigente con `include_stale=true` → `at_min_90d: false` aunque su precio sea el mínimo.
- **B4.** `?include=otra` → se ignora; respuesta sin series.
- **B5.** Producto con `price_usd = null` → `price_usd_source: null`.

## 7. Rendimiento y seguridad

- `at_min_90d` y `below_avg` son expresiones sobre columnas ya unidas (`stats`): sin consultas extra.
- Series: una consulta para todos los `code` de la página (índice `price_code_datetime_index`), agrupada en Python.
- Respuesta con series acotada: 24 productos × 30 puntos como máximo.

## 8. Criterios de aceptación

- [ ] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa.
- [ ] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [ ] Sin migraciones (no toca tablas que escribe Airflow).
- [ ] Filas B-28, B-42 y B-43 actualizadas; aviso al front (campos nuevos en `RawProductListItem`).

## 9. Decisiones abiertas

- ✅ **D1 y D3 → resueltas por la decisión del dueño (§9b): todo en US$.** `at_min_90d` = vigente,
  `price_usd <= mínimo US$ de 90 días`, `máximo > mínimo` y 7 días o más (hoy 689 productos). Campo nuevo
  `price_last_changed_at`: última fecha en que la tienda cambió el precio en US$ (`null` si nunca cambió), para el
  mensaje "Precio sin cambios desde…" del front. "Bajaron hoy" usa el cambio en US$ (enmienda de
  `estadisticas-precio`). `below_avg` también en US$. La serie de 30 días, en US$ (C3).
- ✅ **D2, D4, D5, D6:** aprobadas por el dueño con la recomendación (2026-12-12).
- ❓ **D4. Orden de H-d.** ¿Qué 4–6 productos mostrar de los ~300? *Recomendación:* `ordering=-below_avg` (los que
  más bajaron respecto de lo normal), que es lo que hace útil la sección. Alternativa sin código nuevo:
  `-price_drop`, pero casi todos tienen cambio 0 ese día.
- ❓ **D5. Tope de 24 con series.** *Recomendación:* sí; el home pide 8 y el payload queda acotado. Sin tope, alguien
  podría pedir 100 × 30 puntos.
- ❓ **D6. Forma de la serie.** *Recomendación:* `[{date, price_pen}]` (igual que `prices/`, sin `price_usd`). Más
  liviano sería un arreglo de números, pero sin fechas el front no sabe si faltan días.

## 9b. Moneda principal US$

Decisión del dueño (2026-12-12): **la moneda principal es el US$**. Las tiendas fijan el precio en dólares y los soles son su conversión con su tipo de cambio; analizar en soles mezcla movimientos del tipo de cambio con cambios reales de precio. El análisis (estadísticas, cambio del día, mínimo, "bajaron hoy") se hace en US$; el front muestra US$ como principal y S/ como conversión informativa.

## 10. Historial

- 2026-12-12: borrador inicial.
- 2026-12-12: D2, D4, D5 y D6 aceptadas por el dueño; D1 y D3 revisadas con el dato de US$ vs. S/.
- 2026-12-12: D1 y D3 resueltas por la decisión del dueño (moneda principal US$).
