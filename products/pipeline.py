"""Cierre del pipeline diario (spec carga-scraper R10, D2, B5). Lo usan `cerrar_corrida` y el endpoint interno."""
import io
import logging

from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from .models import ScrapeRun

logger = logging.getLogger(__name__)

CLOSABLE_STATUSES = ('ok', 'partial')  # R9/R10: con `failed` (o `running`) no se cierra ni se revalida
ADVISORY_LOCK_KEY = 7300051  # fijo: un solo cierre a la vez en toda la base (BE-064)


class RunNotFound(Exception):
    pass


class RunNotClosable(Exception):
    pass


class RunInProgress(Exception):
    """Otro proceso (endpoint o comando) ya está cerrando una corrida."""


def close_run(run_id):
    """
    `refrescar_estadisticas` → `agrupar_productos` → `finished_at = now()`, en ese orden (R10).

    Un solo cierre a la vez: `pg_try_advisory_lock` de sesión; si otro proceso lo tiene, lanza `RunInProgress`.

    Si un paso falla, la excepción sube y `finished_at` no se toca (B5): la corrida siguiente reintenta todo. Los pasos
    ya aplicados **no se revierten** (p. ej. las estadísticas refrescadas quedan refrescadas). Cerrar una corrida ya
    cerrada vuelve a correr los pasos y renueva `finished_at` (idempotente). La salida de los comandos se captura y,
    si algo falla, va al log.
    """
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_lock(%s)', [ADVISORY_LOCK_KEY])
        if not cursor.fetchone()[0]:
            raise RunInProgress(run_id)
    try:
        try:
            run = ScrapeRun.objects.get(pk=run_id)
        except ScrapeRun.DoesNotExist:
            raise RunNotFound(run_id)
        if run.status not in CLOSABLE_STATUSES:
            raise RunNotClosable(f"La corrida {run_id} está en estado '{run.status}'; solo se cierra con ok o partial.")
        output = io.StringIO()
        try:
            call_command('refrescar_estadisticas', stdout=output)
            call_command('agrupar_productos', stdout=output)
        except Exception:
            logger.error('Cierre de la corrida %s falló; salida de los pasos:\n%s', run_id, output.getvalue())
            raise
        run.finished_at = timezone.now()
        run.save(update_fields=['finished_at'])
        return run
    finally:
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_unlock(%s)', [ADVISORY_LOCK_KEY])
