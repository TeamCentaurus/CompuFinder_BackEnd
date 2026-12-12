from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    """
    Recalcula `products_pricestats` (spec estadisticas-precio R7).

    `CONCURRENTLY`: la API sigue leyendo la versión anterior mientras se recalcula. Airflow puede ejecutar el mismo
    SQL directamente (tarea `calcular_estadisticas_90d`, D2).
    """

    help = "Recalcula la vista materializada de estadísticas de precio (90 días, cambio vs. ayer, primera vez visto)."

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY products_pricestats")
            cursor.execute("SELECT count(*), max(computed_at) FROM products_pricestats")
            rows, computed_at = cursor.fetchone()
        self.stdout.write(self.style.SUCCESS(f"products_pricestats: {rows} productos, calculado {computed_at}"))
