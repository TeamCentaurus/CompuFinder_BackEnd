from django.core.management.base import BaseCommand, CommandError

from products.pipeline import RunInProgress, RunNotClosable, RunNotFound, close_run


class Command(BaseCommand):
    """
    Cierra una corrida del scraper (spec carga-scraper R10, B5): refrescar_estadisticas → agrupar_productos →
    `finished_at = now()`. Si un paso falla, `finished_at` queda nulo y el comando termina con error.
    """

    help = "Cierra el pipeline de una corrida (estadísticas, agrupado y finished_at)."

    def add_arguments(self, parser):
        parser.add_argument('run_id', type=int)

    def handle(self, *args, **options):
        try:
            run = close_run(options['run_id'])
        except RunNotFound:
            raise CommandError(f"No existe la corrida {options['run_id']}.")
        except RunInProgress:
            raise CommandError('Ya se está cerrando una corrida; reintentar cuando termine.')
        except RunNotClosable as error:
            raise CommandError(str(error))
        self.stdout.write(self.style.SUCCESS(f"Corrida {run.pk} cerrada: finished_at={run.finished_at.isoformat()}"))
