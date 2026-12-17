# Spec moneda-usd (BE-061): la vista `products_pricestats` calcula en la moneda base de la tienda del producto
# (`products_company.price_base_currency`, R4). Los campos `*_usd` y `*_pen` de estadísticas se llenan solo en la
# moneda de estadística y van NULL en la otra (R6); `price_change_1d_pct` se llena siempre que haya día anterior.
# No toca tablas que escribe el scraper: solo la vista materializada.

import importlib

import django.db.models.deletion
from django.db import migrations, models

OLD_VIEW_SQL = importlib.import_module('products.migrations.0007_estadisticas_en_usd').VIEW_SQL

# R1: día = fecha en America/Lima. R2: un precio por día (la última fila del día).
# R3': ventana de 90 días que termina en el último día con scrape (global).
# R4: la serie "base" es price_pen si la tienda fija el precio en soles, price_usd si no.
# R4': cambio vs. el día calendario anterior, solo si existe (B6). pct = cambio / precio del día anterior.
# home-precios D1: price_last_changed_at = último día con precio base distinto del día con dato anterior.
VIEW_SQL = """
DROP MATERIALIZED VIEW IF EXISTS products_pricestats;

CREATE MATERIALIZED VIEW products_pricestats AS
WITH daily AS (
    SELECT DISTINCT ON (p.code, p.day)
           p.code, p.day, p.price_usd, p.price_pen,
           CASE WHEN c.price_base_currency = 'PEN' THEN p.price_pen ELSE p.price_usd END AS price_base,
           c.price_base_currency AS cur
      FROM (SELECT code,
                   (datetime_scraper AT TIME ZONE 'America/Lima')::date AS day,
                   price_usd,
                   price_pen,
                   datetime_scraper
              FROM products_price
             WHERE datetime_scraper IS NOT NULL) AS p
      JOIN products_product AS pr ON pr.code = p.code
      JOIN products_company AS c ON c.id = pr.company_id
     ORDER BY p.code, p.day, p.datetime_scraper DESC
),
anchor AS (
    SELECT max(day) AS last_day FROM daily
),
window_stats AS (
    SELECT d.code,
           min(d.price_usd)           AS min_usd,
           max(d.price_usd)           AS max_usd,
           round(avg(d.price_usd), 2) AS avg_usd,
           min(d.price_pen)           AS min_pen,
           max(d.price_pen)           AS max_pen,
           round(avg(d.price_pen), 2) AS avg_pen,
           count(*)::integer          AS price_days_90d
      FROM daily AS d, anchor AS a
     WHERE d.day > a.last_day - 90 AND d.day <= a.last_day
     GROUP BY d.code
),
last_day AS (
    SELECT DISTINCT ON (code) code, day, cur, price_usd, price_pen, price_base
      FROM daily
     ORDER BY code, day DESC
),
changes AS (
    SELECT code, max(day) AS price_last_changed_at
      FROM (SELECT code, day, price_base,
                   lag(price_base) OVER (PARTITION BY code ORDER BY day) AS prev_base
              FROM daily) AS c
     WHERE prev_base IS NOT NULL AND price_base <> prev_base
     GROUP BY code
),
first_seen AS (
    SELECT p.code, min(p.datetime_scraper) AS first_seen_at
      FROM products_price AS p
     WHERE p.datetime_scraper IS NOT NULL
     GROUP BY p.code
)
SELECT f.code,
       l.cur::varchar(3)                                                    AS stats_currency,
       CASE WHEN l.cur = 'USD' THEN w.min_usd END                           AS price_min_90d_usd,
       CASE WHEN l.cur = 'USD' THEN w.max_usd END                           AS price_max_90d_usd,
       CASE WHEN l.cur = 'USD' THEN w.avg_usd END                           AS price_avg_90d_usd,
       CASE WHEN l.cur = 'PEN' THEN w.min_pen END                           AS price_min_90d_pen,
       CASE WHEN l.cur = 'PEN' THEN w.max_pen END                           AS price_max_90d_pen,
       CASE WHEN l.cur = 'PEN' THEN w.avg_pen END                           AS price_avg_90d_pen,
       w.price_days_90d,
       CASE WHEN l.cur = 'USD' THEN prev.price_usd END                      AS price_prev_day_usd,
       CASE WHEN l.cur = 'USD' THEN l.price_usd - prev.price_usd END       AS price_change_1d_usd,
       CASE WHEN l.cur = 'PEN' THEN prev.price_pen END                      AS price_prev_day_pen,
       CASE WHEN l.cur = 'PEN' THEN l.price_pen - prev.price_pen END       AS price_change_1d_pen,
       CASE WHEN prev.price_base > 0
            THEN LEAST(GREATEST(round((l.price_base - prev.price_base) * 100 / prev.price_base, 2),
                                -99999.99), 99999.99)::numeric(7,2)
       END                                                                  AS price_change_1d_pct,
       f.first_seen_at,
       ch.price_last_changed_at,
       now()                                                                AS computed_at
  FROM first_seen AS f
  LEFT JOIN window_stats AS w ON w.code = f.code
  LEFT JOIN last_day AS l ON l.code = f.code
  LEFT JOIN daily AS prev ON prev.code = f.code AND prev.day = l.day - 1
  LEFT JOIN changes AS ch ON ch.code = f.code;

CREATE UNIQUE INDEX products_pricestats_code ON products_pricestats (code);
"""

REVERSE_SQL = "DROP MATERIALIZED VIEW IF EXISTS products_pricestats;\n" + OLD_VIEW_SQL

DECIMAL = dict(decimal_places=2, max_digits=10, null=True)


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0008_moneda_usd_columnas'),
    ]

    operations = [
        migrations.RunSQL(VIEW_SQL, REVERSE_SQL),
        # Modelo no gestionado: estas operaciones solo actualizan el estado de Django, no la base.
        migrations.DeleteModel(name='PriceStats'),
        migrations.CreateModel(
            name='PriceStats',
            fields=[
                ('code', models.OneToOneField(db_column='code', on_delete=django.db.models.deletion.DO_NOTHING, primary_key=True, related_name='stats', serialize=False, to='products.product')),
                ('stats_currency', models.CharField(max_length=3, null=True)),
                ('price_min_90d_pen', models.DecimalField(**DECIMAL)),
                ('price_max_90d_pen', models.DecimalField(**DECIMAL)),
                ('price_avg_90d_pen', models.DecimalField(**DECIMAL)),
                ('price_prev_day_pen', models.DecimalField(**DECIMAL)),
                ('price_change_1d_pen', models.DecimalField(**DECIMAL)),
                ('price_change_1d_pct', models.DecimalField(decimal_places=2, max_digits=7, null=True)),
                ('price_min_90d_usd', models.DecimalField(**DECIMAL)),
                ('price_max_90d_usd', models.DecimalField(**DECIMAL)),
                ('price_avg_90d_usd', models.DecimalField(**DECIMAL)),
                ('price_days_90d', models.IntegerField(null=True)),
                ('price_prev_day_usd', models.DecimalField(**DECIMAL)),
                ('price_change_1d_usd', models.DecimalField(**DECIMAL)),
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
