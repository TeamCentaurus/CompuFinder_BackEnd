from django.core.management.base import BaseCommand
from django.db import transaction

from products.models import Company

# Nombres canónicos (contrato-scraper §3): el scraper los usa tal cual. Moneda en que cada tienda fija el precio
# (spec moneda-usd D1, R5).
STORES = {
    'Computer Shopper': 'USD',
    'MemoryKings': 'USD',
    'Impacto': 'USD',  # BE-078: fija el precio en US$; su web calcula los soles con su tasa
    'CGS Computer': 'PEN',
    'CompuVision': 'USD',  # spec tienda-compuvision (BE-065): publica en US$
}


class Command(BaseCommand):
    """
    Crea o corrige las tiendas canónicas con su `price_base_currency` (spec moneda-usd D1). Idempotente (upsert por `name`).
    Correr en el deploy, después de `migrate` y antes de la primera carga del scraper (la base arranca vacía, ADR 0016).
    """

    help = "Crea/actualiza las tiendas canónicas con su moneda base (idempotente)."

    def handle(self, *args, **options):
        with transaction.atomic():
            for name, currency in STORES.items():
                company, created = Company.objects.update_or_create(name=name,
                                                                    defaults={'price_base_currency': currency})
                self.stdout.write(f"{'creada' if created else 'ok'}: {company.name} = {currency}")
