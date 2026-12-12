# Spec: estadísticas de precio (90 días, cambio vs. ayer, primera vez visto) e historial por rango

> **Estado:** `aprobada`
> **Tareas:** BE-022 (estadísticas 90 días y cambio del día), BE-026 (`first_seen_at`), BE-021 (`prices/` con
> rango), BE-033 (órdenes `-price_drop` y `-created_at`)
> **Contrato:** B-03, B-14, B-23, B-25, B-40, B-41, B-45, B-62 de
> `../CompuFinder_FrontEnd/docs/backend-requirements.md`; `../CompuFinder_FrontEnd/lib/price-verdict.ts`
> (usa `min`, `max`, `avg`, `days`; sin veredicto con menos de 7 días); `frontend-architecture.md` §4.2 (tarea
> `calcular_estadisticas_90d` del DAG)
> **Fuentes:** `products/models.py`, `views.py`; base local (238.833 precios, 87 días, análisis del 2026-12-11)
> **Aprobada por:** el dueño, 2026-12-11 (D1–D8 con la recomendación de Claude)

---

## 1. Objetivo

Que el front pueda decir si un precio es bueno ("el más bajo en 90 días", "5 % más barato que lo normal"), mostrar
"↓ S/ 300 vs. ayer", ordenar el catálogo por "mayor baja" y "más recientes", y dibujar el gráfico de historial por
rango (1, 3, 6 y 12 meses), **sin pedir una consulta extra por producto**.

## 2. Alcance

**Incluye:**

- Vista materializada `products_pricestats` (una fila por producto) y su refresco.
- Campos nuevos en `products-list` y `product-detail` (forma v2 de `specs/products-list-v2.md`).
- Órdenes `-price_drop` y `-created_at` en `products-list`.
- `prices/?code=` con `desde`/`hasta`, un punto por día y sin `404` cuando no hay datos.

**No incluye** (y dónde se resuelve):

- La tarea del DAG que refresca la vista: cambio en `CompuFinder_scraping` (ver D2); aquí solo el comando de Django.
- Filtro `at_min_90d` (B-28) y serie de 30 días (B-42): Bloque 4 (BE-041, BE-042); la vista ya deja el dato listo.
- Estadísticas por grupo/modelo: son por oferta (`specs/producto-agrupado.md`).

## 3. Contrato de datos

### Vista materializada

```sql
CREATE MATERIALIZED VIEW products_pricestats AS …   -- reglas R1–R7
CREATE UNIQUE INDEX products_pricestats_code ON products_pricestats (code);  -- para REFRESH … CONCURRENTLY
```

| Columna | Tipo | Regla |
| ------- | ---- | ----- |
| `code` | varchar (PK lógica) | — |
| `price_min_90d`, `price_max_90d`, `price_avg_90d` | numeric(10,2) | R3 |
| `price_days_90d` | integer | R3 |
| `price_prev_day` | numeric(10,2), nullable | R4 |
| `price_change_1d` | numeric(10,2), nullable | R4 |
| `first_seen_at` | timestamptz | R5 |
| `computed_at` | timestamptz | R7 |

- Modelo Django `PriceStats` con `managed = False` y `OneToOneField` a `Product` por `code`: Django lo lee, la
  migración `RunSQL` (con `reverse_sql`) lo crea.
- Índice nuevo `products_price (code, datetime_scraper)` para el cálculo y para `prices/` con rango.
- No toca columnas que escribe Airflow.

### Campos en `products-list` y `product-detail`

```json
{
  "code": "018025001",
  "price_pen": "3066.11",
  "price_min_90d": "2950.00",
  "price_max_90d": "3290.40",
  "price_avg_90d": "3101.27",
  "price_days_90d": 61,
  "price_change_1d": "-120.00",
  "first_seen_at": "2024-10-28T05:00:02Z"
}
```

Sin fila en la vista (producto nuevo, todavía sin refrescar): los seis campos en `null`.

### `GET /api/v1/products/prices/?code=<code>&desde=2024-11-01&hasta=2025-01-20`

```json
[
  { "date": "2024-11-01", "price_pen": "3150.00", "price_usd": "830.00", "discount": null }
]
```

## 4. Reglas

- **R1. Día = fecha en hora de Lima** (`America/Lima`, UTC−5) del `datetime_scraper`. La base guarda UTC.
- **R2. Un precio por día.** Si un producto tiene varias filas el mismo día (pasa: 2.144 casos, p. ej. Sercoplus el
  2024-10-26 a las 00:05 y 00:30), vale **la última** de ese día.
- **R3. Ventana de 90 días.** Días del producto dentro de los 90 días que terminan en el **último día con scrape**
  (global, el mismo dato que `scrape-status`), incluido ese día ❓ D3. `min`, `max` y `avg` son de esos precios
  diarios en `price_pen`; `avg` redondeado a 2 decimales; `price_days_90d` = cuántos días tienen precio.
- **R4. Cambio del día.** `price_change_1d = precio del último día del producto − precio del día anterior`, **solo
  si** ese día anterior es exactamente el día calendario previo; si falta (scrape fallido, como Impacto el
  2025-01-15), `null` ❓ D4. Negativo = bajó. `price_prev_day` es el precio de ese día anterior.
- **R5. `first_seen_at`** = `datetime_scraper` más antiguo del producto en `products_price` (todo el historial, no
  solo 90 días).
- **R6. No vigentes.** Las estadísticas se calculan para todos; `price_change_1d` se envía `null` si el producto no
  es vigente (`is_current: false`, R3 de `products-list-v2`): un cambio de hace semanas no es "vs. ayer".
- **R7. Refresco.** `manage.py refrescar_estadisticas` ejecuta `REFRESH MATERIALIZED VIEW CONCURRENTLY
  products_pricestats` (la API sigue leyendo la versión anterior mientras se recalcula). `computed_at` = hora del
  refresco.
- **R8. `price_drop`** es solo un nombre de orden: `ordering=-price_drop` = mayor baja primero = `price_change_1d`
  ascendente (el más negativo primero). Los que no bajaron (`>= 0`) o tienen `null` van **al final**, por precio.
  ❓ D5.
- **R9. `created_at`** es solo un nombre de orden: `ordering=-created_at` = `first_seen_at` descendente ("más
  recientes"). El campo que se envía es `first_seen_at` (B-14 y B-45 con un solo campo) ❓ D6.
- **R10. `prices/` con rango.** `desde` y `hasta` son fechas `AAAA-MM-DD` en hora de Lima, inclusivas, ambas
  opcionales (sin ellas: todo el historial). Respuesta: un elemento por día (R2), ordenado por fecha ascendente,
  **sin paginar**.
- **R11. `prices/` sin datos.** Código existente sin precios en el rango → `200` con `[]`. Código inexistente →
  `404`. Sin `code` → `400`.

## 5. Escenarios

- **E1.** Dado un producto con precios diarios 100, 90, 120 y 110 (último día = último scrape), cuando
  `GET product-detail/<code>` tras refrescar, entonces `price_min_90d = "90.00"`, `price_max_90d = "120.00"`,
  `price_avg_90d = "105.00"`, `price_days_90d = 4`.
- **E2.** Dado un producto con un precio de hace 100 días (50) y otros dentro de los 90 (100, 110), cuando se
  refresca, entonces `price_min_90d = "100.00"` (el de hace 100 días no cuenta) y `first_seen_at` es la fecha de hace
  100 días.
- **E3.** Dado un producto con dos filas el mismo día (00:05 → 100, 00:30 → 95), cuando se refresca, entonces ese
  día vale 95 (R2).
- **E4.** Dado un producto vigente con 3.186,11 ayer y 3.066,11 hoy, cuando se refresca, entonces
  `price_change_1d = "-120.00"`.
- **E5.** Dado un producto con precio hoy y el último anterior hace 2 días, cuando se refresca, entonces
  `price_change_1d = null` (R4).
- **E6.** Dado tres productos con `price_change_1d` −300, −50 y +20, y uno con `null`, cuando
  `GET products-list/?ordering=-price_drop`, entonces el orden es −300, −50, y después +20 y el `null`.
- **E7.** Dado dos productos vistos por primera vez el 2024-10-28 y el 2025-01-10, cuando `?ordering=-created_at`,
  entonces el del 2025-01-10 va primero.
- **E8.** Dado precios del 2024-10-31, 2024-11-01 y 2024-11-02, cuando
  `GET prices/?code=<code>&desde=2024-11-01&hasta=2024-11-02`, entonces trae 2 elementos con `date` "2024-11-01" y
  "2024-11-02".
- **E9.** Dado un producto existente sin precios en el rango pedido, cuando `GET prices/?code=<code>&desde=…`,
  entonces `200` con `[]`.
- **E10.** Dado un producto insertado después del último refresco, cuando `GET product-detail/<code>`, entonces los
  campos de estadísticas vienen en `null` y la respuesta es `200`.
- **E11.** Dado una lista de 24 productos, cuando `GET products-list/`, entonces las estadísticas llegan en la misma
  consulta (sin N+1; test con `assertNumQueries`).

## 6. Casos borde

- **B1.** Precio registrado a las 23:30 de Lima (04:30 UTC del día siguiente) → cuenta para el día de Lima (R1).
- **B2.** Producto con un solo día de historial → `min = max = avg = precio`, `price_days_90d = 1`,
  `price_change_1d = null` (el front no da veredicto: `max === min`).
- **B3.** `prices/?code=<code>&desde=2025-13-01` → `400`.
- **B4.** `desde` posterior a `hasta` → `400`.
- **B5.** `prices/` sin `code` → `400` (hoy responde `404`: cambio de comportamiento, avisar al front).
- **B6.** Base sin precios → la vista queda vacía; listas y detalle responden con estadísticas `null`.
- **B7.** `refrescar_estadisticas` corrido dos veces seguidas → mismo resultado, sin error.

## 7. Rendimiento y seguridad

- El cálculo completo tarda ~0,2 s con los datos locales (agregado de 90 días medido: 174 ms); crece con el
  historial, por eso se materializa y no se calcula en cada request (B-62).
- Lista y detalle: `LEFT JOIN` a la vista vía `select_related`, una consulta.
- `REFRESH … CONCURRENTLY` no bloquea las lecturas. Requiere el índice único sobre `code`.
- `prices/` sin paginar: como mucho un elemento por día (≈365 por año).

## 8. Criterios de aceptación

- [ ] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa.
- [ ] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [ ] Las migraciones no rompen los `INSERT` de Airflow (vista e índice; ninguna columna nueva en `products_*`).
- [ ] `refrescar_estadisticas` corrido en la base local; valores revisados a mano en 3 productos.
- [ ] Filas B-03, B-14, B-23, B-25, B-40, B-41, B-45 y B-62 actualizadas; aviso al front (`prices/` cambia de forma
  y ya no da `404` sin datos).

## 9. Decisiones abiertas

- ❓ **D1. ¿Vista materializada, tabla escrita por Airflow o cálculo en cada request?** *Recomendación:* **vista
  materializada**. La define Django (versionada en migraciones), Airflow solo ejecuta `REFRESH`, y no hay que
  mantener SQL de cálculo en dos repos. Calcular en cada request no permite ordenar todo el catálogo por
  `-price_drop` sin agregar 240 mil filas.
- ❓ **D2. ¿Quién refresca?** *Recomendación:* tarea `calcular_estadisticas_90d` del DAG (ya prevista en el front,
  §4.2), que ejecuta `REFRESH MATERIALIZED VIEW CONCURRENTLY products_pricestats` con la conexión de Airflow, antes
  de `notificar_frontend`. Mientras tanto, el comando de Django a mano o por cron.
- ❓ **D3. Ancla de la ventana.** *Recomendación:* el último día con scrape (global), no "hoy". Si el DAG falla dos
  días, la ventana no se vacía; y con los datos locales (ene-2025) las estadísticas siguen teniendo sentido.
- ❓ **D4. "Vs. ayer" con un día faltante.** *Recomendación:* `null` (no comparar con hace 2 días). Alternativa:
  comparar con el último día anterior disponible, y llamarlo "vs. último registro".
- ❓ **D5. Productos sin baja en `-price_drop`.** *Recomendación:* al final, ordenados por `price_pen`; el front ya
  cae a `-discount` cuando no hay bajas ("Mayores descuentos").
- ❓ **D6. `created_at`.** El contrato propone `created_at` (B-14) y `first_seen_at` (B-45). *Recomendación:* un solo
  campo, `first_seen_at`, y el orden se sigue llamando `created_at` para que coincida con la tabla de traducción del
  front. Ojo: los productos del inicio del respaldo (oct-2024) tienen como "alta" el primer scrape, no su alta real.
- ❓ **D7. Moneda de las estadísticas.** *Recomendación:* solo `price_pen` (el front compara en soles). `price_usd` se
  puede agregar después sin romper nada.
- ❓ **D8. Forma de `prices/`.** Hoy devuelve `code`, `price_usd`, `price_pen`, `discount`, `datetime_scraper`, con
  filas repetidas por día y paginado solo con `limit`. *Recomendación:* la forma nueva por día (`date`) sin paginar;
  el front todavía no la consume.

## 9b. Enmienda: moneda principal US$

Decisión del dueño (2026-12-12): **la moneda principal es el US$**. Las tiendas fijan el precio en dólares y los soles son su conversión con su tipo de cambio; analizar en soles mezcla movimientos del tipo de cambio con cambios reales de precio. El análisis (estadísticas, cambio del día, mínimo, "bajaron hoy") se hace en US$; el front muestra US$ como principal y S/ como conversión informativa.

Reglas que cambian (reemplazan a las originales cuando se implemente):

- **R3'.** `min`, `max`, `avg` y días de la ventana de 90 días se calculan sobre `price_usd` diario (mismo R1/R2).
- **R4'.** `price_change_1d` = `price_usd` del último día − `price_usd` del día calendario anterior (en US$).
- **R8'.** `-price_drop` ordena por ese cambio en US$.
- Campos: ver C1. `prices/` no cambia (ya trae las dos monedas por día).

## 10. Historial

- 2026-12-11: borrador inicial.
- 2026-12-11: aprobada por el dueño (D1–D8 con la recomendación).
- 2026-12-12: enmienda "moneda principal US$" (§9b), por decisión del dueño; detalles C1–C3 por confirmar.
