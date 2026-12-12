# Spec estadisticas-precio (R1–R7): vista materializada `products_pricestats` y su modelo no gestionado.
# No toca tablas que escribe Airflow: la vista solo lee `products_price`.

import django.db.models.deletion
from django.db import migrations, models

# R1: día = fecha en America/Lima. R2: un precio por día (la última fila del día).
# R3: ventana de 90 días que termina en el último día con scrape (global), incluido.
# R4: cambio vs. el día calendario anterior, solo si existe. R5: first_seen_at = primer registro de todo el historial.
VIEW_SQL = """
CREATE MATERIALIZED VIEW products_pricestats AS
WITH daily AS (
    SELECT DISTINCT ON (code, day)
           code, day, price_pen
      FROM (SELECT code,
                   (datetime_scraper AT TIME ZONE 'America/Lima')::date AS day,
                   price_pen,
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
           min(d.price_pen)           AS price_min_90d,
           max(d.price_pen)           AS price_max_90d,
           round(avg(d.price_pen), 2) AS price_avg_90d,
           count(*)::integer          AS price_days_90d
      FROM daily AS d, anchor AS a
     WHERE d.day > a.last_day - 90 AND d.day <= a.last_day
     GROUP BY d.code
),
last_day AS (
    SELECT DISTINCT ON (code) code, day, price_pen
      FROM daily
     ORDER BY code, day DESC
),
first_seen AS (
    SELECT code, min(datetime_scraper) AS first_seen_at
      FROM products_price
     WHERE datetime_scraper IS NOT NULL
     GROUP BY code
)
SELECT f.code,
       w.price_min_90d,
       w.price_max_90d,
       w.price_avg_90d,
       w.price_days_90d,
       prev.price_pen                   AS price_prev_day,
       l.price_pen - prev.price_pen     AS price_change_1d,
       f.first_seen_at,
       now()                            AS computed_at
  FROM first_seen AS f
  LEFT JOIN window_stats AS w ON w.code = f.code
  LEFT JOIN last_day AS l ON l.code = f.code
  LEFT JOIN daily AS prev ON prev.code = f.code AND prev.day = l.day - 1;

-- Índice único: lo exige REFRESH MATERIALIZED VIEW CONCURRENTLY (R7).
CREATE UNIQUE INDEX products_pricestats_code ON products_pricestats (code);
"""

VIEW_REVERSE_SQL = "DROP MATERIALIZED VIEW IF EXISTS products_pricestats;"


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0004_busqueda_e_indices'),
    ]

    operations = [
        migrations.RunSQL(VIEW_SQL, VIEW_REVERSE_SQL),
        migrations.CreateModel(
            name='PriceStats',
            fields=[
                ('code', models.OneToOneField(db_column='code', on_delete=django.db.models.deletion.DO_NOTHING, primary_key=True, related_name='stats', serialize=False, to='products.product')),
                ('price_min_90d', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_max_90d', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_avg_90d', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_days_90d', models.IntegerField(null=True)),
                ('price_prev_day', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('price_change_1d', models.DecimalField(decimal_places=2, max_digits=10, null=True)),
                ('first_seen_at', models.DateTimeField(null=True)),
                ('computed_at', models.DateTimeField()),
            ],
            options={
                'db_table': 'products_pricestats',
                'managed': False,
            },
        ),
    ]
