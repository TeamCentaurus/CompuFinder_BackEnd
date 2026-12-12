# Spec: producto agrupado por modelo, ofertas y clics

> **Estado:** `borrador`
> **Tareas:** BE-023 (agrupar por modelo), BE-024 (ofertas y clics)
> **Contrato:** B-50, B-51, B-52 y el hallazgo H-04 de `../CompuFinder_FrontEnd/docs/backend-requirements.md`;
> campo `stores_with_stock` de `../CompuFinder_FrontEnd/lib/django-types.ts`
> **Fuentes:** `products/models.py`, `views.py`; base local `compufinder_dev` (respaldo de ene-2025, análisis del
> 2026-12-11 en §0); `../CompuFinder_scraping/airflow/plugins/helpers/funciones_xcom.py` y `FuncionesBD.py`
> (cómo escribe Airflow); `../CompuFinder_FrontEnd/docs/frontend-architecture.md` (A9b, `/ir/[offerId]`)
> **Aprobada por:** (vacío mientras sea borrador)

---

## 0. Análisis de datos (2026-12-11, base local)

Para decidir la estrategia de emparejamiento se midió en la base restaurada (3.622 productos, 3 tiendas):

| Tienda | Productos | Vigentes (vistos el 2025-01-20) | Con código de fabricante (MPN) en el nombre | Formato |
| ------ | --------- | ------------------------------- | -------------------------------------------- | ------- |
| Cyccomputer | 1.266 | 1.162 | 984 (78 %) | `… (PN:WDS100T3B0E-00CHF0)` |
| Impacto | 1.294 | 854 | 1.250 (97 %) | `… (gv-n407swf3oc-12gd) …` (primer paréntesis) |
| Sercoplus | 1.062 | 879 | 0 | No trae MPN; a veces el modelo en el texto (`VIEWSONIC VA220-H`) |

Emparejando por MPN normalizado (minúsculas, solo letras y números):

- **Cyccomputer ↔ Impacto: 274 pares por MPN exacto** (183 entre productos vigentes). En los vigentes: 1 par con
  marca distinta, 0 con categoría distinta, diferencia media de precio 7,9 %. Otros **81** pares adicionales si se
  acepta que un MPN sea prefijo del otro (Impacto trunca algunos: `x670-gaming-x-ax-v`).
- **Sercoplus:** 106 productos contienen en su nombre el MPN de otra tienda (misma marca). La mayoría son correctos
  (monitores Samsung/LG/MSI con el modelo en el nombre), pero hay falsos positivos por MPN corto
  (`LIAN LI V3000PW` ↔ `V3000 PLUS`).
- **Errores de la tienda:** el MPN publicado a veces es de otro producto (un Core i3-14100 de Cyccomputer con el PN
  de un i7-14700; precios 530 vs. 1.518). La diferencia de precio es una buena alarma.
- **Ningún modelo aparece en las 3 tiendas** con este método; dentro de una misma tienda hay 12–14 MPN repetidos.
- MPN duplicados dentro de una tienda: Cyccomputer 12, Impacto 14 (variantes o publicaciones repetidas).

**Conclusión:** con los datos de hoy, agrupar afecta a ~6–8 % de los productos vigentes. El MPN es fiable para
Cyccomputer e Impacto; Sercoplus necesita búsqueda en el nombre (con más riesgo) o emparejamiento manual. Ninguna
estrategia automática es 100 % segura → hace falta una **corrección manual** que el proceso automático respete.

## 1. Objetivo

Que el detalle de un producto muestre "Dónde comprarlo": **el mismo modelo en todas las tiendas** que lo venden, con
su precio, stock y un link de salida que cuente el clic por tienda (`/ir/[offerId]`). Sin cambiar las URLs del front
(`/productos/[code]`) ni la forma en que Airflow escribe `products_product`.

## 2. Alcance

**Incluye:**

- Tabla nueva `products_productgroup` (el "modelo") y FK nullable `Product.group`.
- Comando `manage.py agrupar_productos` (idempotente) que empareja por MPN y respeta las correcciones manuales.
- Corrección manual desde el admin de Django (unir, separar, fijar).
- `product-detail/<code>` agrega `offers` (todas las ofertas del grupo, incluida la propia) y `canonical_code`.
- `GET offers/<code>/` y `POST offers/<code>/click/` (B-51, B-52) con tabla `products_offerclick`.
- `stores_with_stock` en la lista y el detalle.

**No incluye** (y dónde se resuelve):

- Correr el agrupado como tarea del DAG de Airflow: cambio en `CompuFinder_scraping` (tarea nueva al aprobar, ver D6).
- Deduplicar la **lista** por modelo (una fila por grupo): ver D4. El MVP lista ofertas.
- Precios como Decimal, objetos `{name, slug}`, `in_stock`, filtros: `specs/products-list-v2.md` (esta spec reusa su
  forma de oferta).
- Estadísticas de 90 días por grupo: `specs/estadisticas-precio.md` (son por oferta).
- Ranking de populares con los clics (B-54): BE-052.

## 3. Contrato de datos

### Modelo y migraciones

```python
class ProductGroup(models.Model):
    mpn = models.CharField(max_length=80, unique=True, null=True, blank=True)  # MPN normalizado; null si es manual
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

class Product(models.Model):
    ...
    group = models.ForeignKey(ProductGroup, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='products')                      # nuevo
    group_locked = models.BooleanField(default=False, db_default=False)     # nuevo: corrección manual

class OfferClick(models.Model):
    offer = models.ForeignKey(Product, to_field='code', db_column='code', on_delete=models.CASCADE)
    company = models.ForeignKey(Company, on_delete=models.CASCADE)   # copiado al registrar: ranking por tienda
    clicked_at = models.DateTimeField(auto_now_add=True)
```

- `group` nullable y `group_locked` con `db_default`: el upsert de Airflow (`INSERT … ON CONFLICT (code) DO UPDATE
  SET <columnas fijas>`) **no los toca**, así que el agrupado sobrevive a cada scrape. Verificado en `FuncionesBD.py`.
- `ProductGroup` y `OfferClick` las escribe solo Django.
- Índices: `products_product(group_id)`, `products_offerclick(code, clicked_at)`.

### `GET /api/v1/products/product-detail/<code>`

Mantiene los campos de `products-list-v2` (§3 de esa spec) y agrega:

```json
{
  "code": "019116001",
  "canonical_code": "019116001",
  "stores_with_stock": 2,
  "offers": [
    {
      "offer_id": "019116001",
      "company": { "name": "Impacto", "slug": "impacto" },
      "price_pen": "2827.20",
      "price_usd": "744.00",
      "in_stock": true,
      "stock": 1,
      "is_current": true,
      "offer_url": "https://…",
      "datetime_scraper": "2025-01-20T05:00:02Z"
    }
  ]
}
```

- Producto sin grupo: `offers` tiene un solo elemento (él mismo) y `canonical_code` es su `code`.

### `GET /api/v1/products/offers/<code>/`

```json
{ "offer_id": "019116001", "offer_url": "https://…", "company": { "name": "Impacto", "slug": "impacto" } }
```

### `POST /api/v1/products/offers/<code>/click/`

Sin body. Respuesta `204 No Content`.

## 4. Reglas

- **R1. Oferta = `Product`.** `offer_id` es el `code` del producto (ya es único por tienda). No hay tabla de ofertas.
- **R2. Extracción del MPN** (normalizado: minúsculas, sin nada que no sea letra o número; se descarta si tiene menos
  de 5 caracteres):
  - Cyccomputer: el texto de `(PN: …)`.
  - Impacto: el primer paréntesis con 5 o más caracteres alfanuméricos (`-`, `.`, `/` y espacios permitidos).
  - Sercoplus (y tiendas nuevas): sin regla propia; ver R4.
- **R3. Emparejamiento por MPN exacto.** Dos o más productos **de tiendas distintas** con el mismo MPN, la misma
  marca y la misma categoría van al mismo grupo (`ProductGroup.mpn` = ese MPN).
- **R4.** ❓ D2. **Emparejamiento por contención** (tiendas sin MPN): un producto se une a un grupo si su nombre
  normalizado contiene el MPN del grupo, misma marca y categoría, y el MPN tiene **8 o más** caracteres.
- **R5. Alarma de precio.** Si el `price_pen` de un producto difiere más de **40 %** ❓ D3 del más barato del grupo,
  no se agrupa automáticamente; el comando lo informa en su salida para revisión manual.
- **R6. Una tienda, una oferta por grupo.** Si dos productos de la misma tienda tienen el mismo MPN, se agrupa el
  vigente con menor precio; el otro queda sin grupo y se informa.
- **R7. Grupos de 2 o más.** Un producto que no empareja con nadie queda con `group = NULL` (no se crean grupos de 1).
- **R8. Correcciones manuales.** El comando no modifica productos con `group_locked = true`, ni los saca ni los mete
  en grupos. Desde el admin: asignar un producto a un grupo (o a ninguno) marca `group_locked = true`.
- **R9. Idempotencia.** Correr el comando dos veces seguidas no cambia nada la segunda vez. Un grupo que queda con
  menos de 2 productos se borra (sus productos vuelven a `NULL`), salvo que tenga productos con `group_locked`.
- **R10. `offers`** = productos del grupo (o solo el propio), **vigentes primero** (`is_current`), luego con stock,
  luego `price_pen` ascendente, luego `code`. Incluye ofertas no vigentes marcadas `is_current: false` ❓ D5.
- **R11. `is_current` / `in_stock`:** misma definición que `products-list-v2` (R3/R4 de esa spec).
- **R12. `stores_with_stock`** = número de tiendas distintas del grupo con `in_stock = true` (0 o 1 sin grupo).
- **R13. `canonical_code`** = `code` menor (orden de texto) de las ofertas del grupo; el producto propio si no tiene
  grupo. Estable mientras el grupo no cambie. El front lo usa como `<link rel="canonical">` ❓ D7.
- **R14. Clic.** `POST offers/<code>/click/` guarda una fila en `products_offerclick` con la oferta, su tienda y la
  hora. **Sin datos personales** (ni IP, ni user-agent, ni cookies). Responde `204` aunque la oferta no esté vigente.
- **R15.** Los endpoints de ofertas son públicos (mismo `PublicCatalogMixin`). El `POST` no usa sesión ni JWT, así
  que no aplica CSRF.

## 5. Escenarios

- **E1.** Dado un producto de Cyccomputer `… (PN:WDS100T3B0E)` y uno de Impacto `… (wds100t3b0e) …`, misma marca y
  categoría, precios 312,91 y 320,00, cuando corre `agrupar_productos`, entonces ambos quedan en el mismo grupo con
  `mpn = "wds100t3b0e"`.
- **E2.** Dado E1 ya agrupado, cuando el comando corre otra vez, entonces no cambia ningún grupo (R9).
- **E3.** Dado un producto de Sercoplus `MONITOR SAMSUNG LS27C310EALXPE, …` y uno de Impacto con MPN
  `ls27c310ealxpe`, misma marca y categoría, cuando corre el comando, entonces el de Sercoplus entra al grupo (R4).
- **E4.** Dado dos productos con el mismo MPN y precios 530 y 1.518, cuando corre el comando, entonces no se agrupan
  y la salida del comando lista el par (R5).
- **E5.** Dado un producto con `group_locked = true` y `group = NULL`, cuando corre el comando y su MPN coincide con
  otro, entonces sigue sin grupo (R8).
- **E6.** Dado un grupo con ofertas de Impacto (S/ 2.827,20, stock 1) y Cyccomputer (S/ 2.790,00, stock 0), cuando
  `GET product-detail/<code de Impacto>`, entonces `offers` trae las 2, Impacto primero (con stock), y
  `stores_with_stock = 1`.
- **E7.** Dado un producto sin grupo, cuando `GET product-detail/<code>`, entonces `offers` tiene 1 elemento con su
  propio `offer_id` y `canonical_code` es su `code`.
- **E8.** Dado una oferta existente, cuando `GET offers/<code>/`, entonces `200` con `offer_url` = su `link` y su
  tienda.
- **E9.** Dado una oferta existente, cuando `POST offers/<code>/click/`, entonces `204` y hay una fila nueva en
  `products_offerclick` con esa oferta y su `company`, sin IP.
- **E10.** Dado un grupo, cuando Airflow hace el upsert de un producto del grupo (simulado con el mismo
  `INSERT … ON CONFLICT DO UPDATE` de `FuncionesBD.py`), entonces `group_id` y `group_locked` no cambian.

## 6. Casos borde

- **B1.** `GET offers/<code>/` o `POST …/click/` con código inexistente → `404`; el `POST` no guarda nada.
- **B2.** Oferta sin `link` (`NULL`) → `GET offers/<code>/` responde `404` (no hay a dónde ir) ❓ D8; en `offers` del
  detalle aparece con `offer_url: null`.
- **B3.** Nombre con dos paréntesis en Impacto (`(gv-n407swf3oc-12gd) … (3 ventiladores)`) → se toma el primero
  válido (R2).
- **B4.** MPN de menos de 5 caracteres (`(pn: 12)`) → se ignora, el producto no se agrupa por R3.
- **B5.** `GET` a `click/` → `405`.
- **B6.** Grupo cuyos productos quedan todos no vigentes → el detalle sigue mostrando las ofertas con
  `is_current: false`; `stores_with_stock = 0`.
- **B7.** Más de 100 clics por minuto desde la misma IP → `429` (throttling del catálogo). Detrás del BFF todos
  llegan desde la IP de Next: ver BE-003.

## 7. Rendimiento y seguridad

- Detalle: 2 consultas fijas (producto + ofertas del grupo con `select_related('company')`), sin N+1.
- Lista: `stores_with_stock` con `Subquery`/`Count` filtrado sobre `group_id`, una sola consulta por página.
- Comando: trabaja en memoria (≈3.600 filas), una transacción; tarda segundos.
- `products_offerclick` crece con el tráfico: índice `(code, clicked_at)`; retención ❓ D9.
- Sin datos personales en los clics (R14).

## 8. Criterios de aceptación

- [ ] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa.
- [ ] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [ ] Las migraciones no rompen los `INSERT` de Airflow (`group_id` nullable, `group_locked` con `db_default`; E10).
- [ ] `agrupar_productos` corrido en la base local: salida con conteos (grupos, productos agrupados, pares en alarma).
- [ ] Filas B-50, B-51, B-52 y H-04 actualizadas (Estado y Nombre real) en el contrato del front.

## 9. Decisiones abiertas

- ❓ **D1. Estrategia.** (a) MPN automático + corrección manual (esta spec); (b) solo manual desde el admin; (c)
  similitud de nombre (`pg_trgm`) para todos. *Recomendación:* **(a)**. Cubre los 274 pares Cyccomputer↔Impacto sin
  trabajo manual; (b) no escala con 3.600 productos y (c) da muchos falsos positivos con nombres tan distintos entre
  tiendas (`PROCESADOR INTEL CORE I7-12700KF …` vs. `Procesador Intel Core I7 12700kf …`).
- ❓ **D2. Contención para Sercoplus (R4).** ¿Se activa en el MVP? *Recomendación:* sí, con MPN de 8 o más
  caracteres y la alarma de precio (R5); suma ~100 productos y el error típico (MPN corto) queda filtrado.
- ❓ **D3. Umbral de la alarma de precio (R5).** *Recomendación:* 40 %. La diferencia media entre tiendas es 7,9 %;
  los errores vistos superan el 60 %.
- ❓ **D4. ¿La lista muestra una fila por oferta o por grupo?** *Recomendación:* **por oferta en el MVP** (afecta al
  ~6–8 % de los productos); con `stores_with_stock` el front ya puede mostrar "Disponible en N tiendas". Deduplicar
  por grupo cambia el conteo, la paginación y los filtros: spec propia cuando haya más grupos.
- ❓ **D5. Ofertas no vigentes en "Dónde comprarlo".** *Recomendación:* incluirlas al final con
  `is_current: false` (el front las muestra como "sin datos recientes" o las oculta); así no hay que volver a pedir.
- ❓ **D6. ¿Quién corre `agrupar_productos`?** *Recomendación:* en el MVP, a mano o con cron después del scrape; luego
  una tarea del DAG (`BashOperator`/`SSHOperator` que llame al comando, o el mismo SQL desde Airflow). Tarea nueva en
  el backlog del scraper.
- ❓ **D7. Páginas duplicadas.** Con grupos, `/productos/A` y `/productos/B` muestran lo mismo. *Recomendación:*
  `canonical_code` (R13) para el `<link rel="canonical">`; las dos URLs siguen funcionando. Confirmar con el front.
- ❓ **D8. Oferta sin `link`.** *Recomendación:* `404` en `offers/<code>/`; el front no muestra el botón.
- ❓ **D10. Excepción a "catálogo solo `GET`"** (`.claude/rules/api-contract.md`). B-52 pide un `POST` que escribe.
  *Recomendación:* aceptar la excepción solo para `offers/<code>/click/` (sin datos personales, throttled) y
  anotarla en la regla. Alternativa: que Next cuente los clics en sus logs, sin endpoint.
- ❓ **D9. Retención de clics.** *Recomendación:* sin borrado en el MVP (no hay datos personales); revisar a los 6
  meses.

## 10. Historial

- 2026-12-11: borrador inicial con el análisis de la base local (§0).
