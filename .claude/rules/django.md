---
paths:
  - "products/**"
  - "jwt_auth/**"
  - "google_auth/**"
  - "settings/**"
  - "myproject/**"
---

# Reglas Django / DRF

- **El scraper (`../pc-scraper-workspace`) escribe en `products_company`, `products_brand`, `products_category`,
  `products_product`, `products_price` y `products_stock` con SQL**, sin pasar por el ORM (contrato:
  `../compufinder-workspace/docs/contrato-scraper.md`; hoy todavía lo hace el Airflow viejo, `../CompuFinder_scraping`).
  Toda columna nueva en esas tablas: `null=True` o un default **en la base** (`db_default=` de Django 5, o un trigger
  con `RunSQL`). Un `default=` de Python no sirve. No renombrar ni borrar columnas que escribe el scraper sin su
  tarea en el scraper dentro de la misma feature (ADR 0006).
- Vistas con genéricas de DRF (`ListAPIView`, `RetrieveAPIView`). Filtros con `django-filter` en `filters.py`; orden
  con `OrderingFilter` y `ordering_fields` explícitos (nunca `"__all__"`).
- Listas de productos con `LimitOffsetPagination` (`count`, `next`, `previous`, `results`) y `max_limit` definido.
- Nada de `from x import *` en código nuevo.
- Evitar N+1: `select_related` / `prefetch_related`; agregados (`Count`, `Min`, `Max`, `Avg`) con `annotate` en el
  queryset o precalculados (vista materializada o comando posterior a la carga), nunca un `SerializerMethodField` que consulte por fila.
- Montos: `DecimalField` en el modelo y **`DecimalField` en el serializer** (sale como texto `"3199.00"`). No
  `FloatField` en código nuevo (pierde centavos).
- Fechas con zona (`USE_TZ = True`); se guardan en UTC; Lima (`America/Lima`) solo para calcular "días".
- Slugs estables (`SlugField`, únicos) para categoría, marca y tienda; las URLs del front dependen de ellos.
- Cada cambio de modelo trae su migración en el mismo cambio. No editar migraciones ya aplicadas en dev/prod.
- Tests en `<app>/tests.py` (o `<app>/tests/`) con `APITestCase`, citando el ID de la spec: `test_e3_…`, `test_b2_…`.
