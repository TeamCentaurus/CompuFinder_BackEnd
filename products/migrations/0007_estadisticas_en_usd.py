# Enmienda "moneda principal US$" (spec estadisticas-precio §9b, home-precios D1): la vista pasa a calcular en
# dólares, la moneda en que la tienda fija el precio, y agrega `price_last_changed_at`.
# No toca tablas que escribe Airflow: solo la vista materializada (lee `products_price`).

import importlib

import django.db.models.deletion
from django.db import migrations, models

OLD_VIEW_SQL = importlib.import_module('products.migrations.0005_estadisticas_precio').VIEW_SQL

# R1: día = fecha en America/Lima. R2: un precio por día (la última fila del día).
# R3': ventana de 90 días que termina en el último día con scrape (global), en US$.
# R4': cambio vs. el día calendario anterior, en US$, solo si existe.
# home-precios D1: price_last_changed_at = último día con precio US$ distinto del día con dato anterior.
VIEW_SQL = """
DROP MATERIALIZED VIEW IF EXISTS products_pricestats;

CREATE MATERIALIZED VIEW products_pricestats AS
WITH daily AS (
    SELECT DISTINCT ON (code, day)
           code, day, price_usd
      FROM (SELECT code,
                   (datetime_scraper AT TIME ZONE 'America/Lima')::date AS day,
                   price_usd,
                   datetime_scraper
              FROM products_price
             WHERE datetime_scraper IS NOT NULL) AS p
     ORDER BY code, day, datetime_scraper DESC
),
anchor AS (
    SELECT max(day) AS last_day FROM daily
),
window_stats AS (
    SELECT d.code,
           min(d.price_usd)           AS price_min_90d_usd,
           max(d.price_usd)           AS price_max_90d_usd,
           round(avg(d.price_usd), 2) AS price_avg_90d_usd,
           count(*)::integer          AS price_days_90d
      FROM daily AS d, anchor AS a
     WHERE d.day > a.last_day - 90 AND d.day <= a.last_day
     GROUP BY d.code
),
last_day AS (
    SELECT DISTINCT ON (code) code, day, price_usd
      FROM daily
     ORDER BY code, day DESC
),
changes AS (
    SELECT code, max(day) AS price_last_changed_at
      FROM (SELECT code, day, price_usd,
                   lag(price_usd) OVER (PARTITION BY code ORDER BY day) AS prev_usd
              FROM daily) AS c
     WHERE prev_usd IS NOT NULL AND price_usd <> prev_usd
     GROUP BY code
),
first_seen AS (
    SELECT code, min(datetime_scraper) AS first_seen_at
      FROM products_price
     WHERE datetime_scraper IS NOT NULL
     GROUP BY code
)
SELECT f.code,
       w.price_min_90d_usd,
       w.price_max_90d_usd,
       w.price_avg_90d_usd,
       w.price_days_90d,
       prev.price_usd                   AS price_prev_day_usd,
       l.price_usd - prev.price_usd     AS price_change_1d_usd,
       f.first_seen_at,
       ch.price_last_changed_at,
       now()                            AS computed_at
  FROM first_seen AS f
  LEFT JOIN window_stats AS w ON w.code = f.code
  LEFT JOIN last_day AS l ON l.code = f.code
  LEFT JOIN daily AS prev ON prev.code = f.code AND prev.day = l.day - 1
  LEFT JOIN changes AS ch ON ch.code = f.code;

CREATE UNIQUE INDEX products_pricestats_code ON products_pricestats (code);
"""

REVERSE_SQL = "DROP MATERIALIZED VIEW IF EXISTS products_pricestats;\n" + OLD_VIEW_SQL


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0006_producto_agrupado'),
    ]

    operations = [
        migrations.RunSQL(VIEW_SQL, REVERSE_SQL),
        # Modelo no gestionado: estas operaciones solo actualizan el estado de Django, no la base.
        migrations.DeleteModel(name='PriceStats'),
        migrations.CreateModel(
            name='PriceStats',
            fields=[
                ('code', models.OneToOneField(db_column='code', on_delete=django.db.models.deletion.DO_NOTHING, primary_key=True, related_name='stats', serialize=False, to='products.product')),
                ('price_min_90d_usd', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_max_90d_usd', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_avg_90d_usd', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_days_90d', models.IntegerField(null=True)),
                ('price_prev_day_usd', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_change_1d_usd', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('first_seen_at', models.DateTimeField(null=True)),
                ('price_last_changed_at', models.DateField(null=True)),
                ('computed_at', models.DateTimeField()),
            ],
            options={
                'db_table': 'products_pricestats',
                'managed': False,
            },
        ),
    ]
