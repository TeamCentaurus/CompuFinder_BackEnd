from datetime import datetime, time, timezone

from django.core.management.base import BaseCommand, CommandError

from products.models import ApiKey


class Command(BaseCommand):
    """
    Crea una API key e imprime la clave **una sola vez** (spec api-keys R1, R5). En la base solo queda el hash.
    Revocar: `revoked = true` en el admin.
    """

    help = "Crea una API key (la imprime una sola vez)."

    def add_arguments(self, parser):
        parser.add_argument('nombre')
        parser.add_argument('--tier', choices=['first-party', 'external'], required=True)
        parser.add_argument('--expira', metavar='YYYY-MM-DD', help='Vence al final de ese día (UTC).')

    def handle(self, *args, nombre, tier, expira, **options):
        expiry = None
        if expira:
            try:
                expiry = datetime.combine(datetime.strptime(expira, '%Y-%m-%d').date(), time.max, timezone.utc)
            except ValueError:
                raise CommandError('--expira debe tener el formato YYYY-MM-DD.')
        try:
            api_key, key = ApiKey.objects.create_key(name=nombre, tier=tier, expiry_date=expiry)
        except Exception as error:  # p. ej. nombre demasiado largo (50)
            raise CommandError(f'No se pudo crear la clave: {error}')
        self.stdout.write(f'Clave creada: {api_key.name} ({api_key.tier}, prefijo {api_key.prefix})')
        self.stdout.write('Guardarla ahora: no se vuelve a mostrar.')
        self.stdout.write(key)
