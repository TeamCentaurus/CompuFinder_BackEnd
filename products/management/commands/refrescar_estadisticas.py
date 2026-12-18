from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    """
    Recalcula `products_pricestats` (spec estadisticas-precio R7).

    `CONCURRENTLY`: la API sigue leyendo la versión anterior mientras se recalcula. Airflow puede ejecutar el mismo
    SQL directamente (tarea `calcular_estadisticas_90d`, D2).
    """

    help = "Recalcula la vista materializada de estadísticas de precio (90 días, cambio vs. ayer, primera vez visto)."

    def handle(self, *args, **options):
        # moneda-usd R5: una tienda con filas `fx` (US$ calculado de soles) debe tener base 'PEN'; si no, las
        # estadísticas saldrían en US$ derivados del TC.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT DISTINCT c.name FROM products_company c JOIN products_product p ON p.company_id = c.id "
                "WHERE p.price_usd_source = 'fx' AND c.price_base_currency <> 'PEN' ORDER BY c.name")
            bad = [row[0] for row in cursor.fetchall()]
        if bad:
            raise CommandError("R5 (moneda-usd): tiendas con precios 'fx' y price_base_currency distinta de 'PEN': "
                               f"{', '.join(bad)}. Corregirlo (manage.py sembrar_tiendas o admin) y reintentar.")
        with connection.cursor() as cursor:
            cursor.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY products_pricestats")
            cursor.execute("SELECT count(*), max(computed_at) FROM products_pricestats")
            rows, computed_at = cursor.fetchone()
        self.stdout.write(self.style.SUCCESS(f"products_pricestats: {rows} productos, calculado {computed_at}"))
