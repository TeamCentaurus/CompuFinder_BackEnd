---
paths:
  - "products/**"
  - "jwt_auth/**"
  - "google_auth/**"
  - "settings/**"
  - "myproject/**"
---

# Reglas Django / DRF

- **Airflow escribe en `products_company`, `products_brand`, `products_category`, `products_product`,
  `products_price` y `products_stock` con SQL crudo** (`../CompuFinder_scraping/airflow/plugins/helpers/funciones_xcom.py`).
  Toda columna nueva en esas tablas: `null=True` o un default **en la base** (`db_default=` de Django 5, o un
  trigger con `RunSQL`). Un `default=` de Python no sirve: Airflow no pasa por el ORM. No renombrar ni borrar
  columnas que Airflow escribe sin cambiar antes el DAG.
- Vistas con genéricas de DRF (`ListAPIView`, `RetrieveAPIView`). Filtros con `django-filter` en `filters.py`; orden
  con `OrderingFilter` y `ordering_fields` explícitos (nunca `"__all__"`).
- Listas de productos con `LimitOffsetPagination` (`count`, `next`, `previous`, `results`) y `max_limit` definido.
- Nada de `from x import *` en código nuevo.
- Evitar N+1: `select_related` / `prefetch_related`; agregados (`Count`, `Min`, `Max`, `Avg`) con `annotate` en el
  queryset o precalculados por Airflow, nunca un `SerializerMethodField` que consulte por fila.
- Montos: `DecimalField` en el modelo y **`DecimalField` en el serializer** (sale como texto `"3199.00"`). No
  `FloatField` en código nuevo (pierde centavos).
- Fechas con zona (`USE_TZ = True`); se guardan en UTC; Lima (`America/Lima`) solo para calcular "días".
- Slugs estables (`SlugField`, únicos) para categoría, marca y tienda; las URLs del front dependen de ellos.
- Cada cambio de modelo trae su migración en el mismo cambio. No editar migraciones ya aplicadas en dev/prod.
- Tests en `<app>/tests.py` (o `<app>/tests/`) con `APITestCase`, citando el ID de la spec: `test_e3_…`, `test_b2_…`.
