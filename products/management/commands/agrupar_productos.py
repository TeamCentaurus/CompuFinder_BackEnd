from django.core.management.base import BaseCommand
from django.db import transaction

from products.grouping import apply_plan, load_offers, plan_groups


class DryRun(Exception):
    pass


class Command(BaseCommand):
    """
    Agrupa ofertas de distintas tiendas por código de fabricante (spec producto-agrupado R2–R9).

    Solo para uso manual: desde homologacion-productos R12 el agrupado lo hace el scraper (`homologar`) y el cierre de
    corrida ya no llama a este comando. No correrlo mientras el scraper homologue: pisa los grupos `llm`.

    Idempotente: correrlo dos veces seguidas no cambia nada la segunda vez. No toca productos con
    `group_locked = true` (correcciones del admin). Informa los pares que no agrupó por la alarma de precio para
    revisarlos a mano.
    """

    help = ("Agrupa productos de distintas tiendas por código de fabricante (MPN). Uso manual. ADVERTENCIA: no "
            "correrlo mientras el scraper homologue, porque pisa los grupos `llm` (--dry-run no guarda nada).")

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Calcula y muestra los cambios sin guardarlos.')
        parser.add_argument('--verbose-alarms', action='store_true', help='Lista cada alarma y duplicado.')

    def handle(self, *args, dry_run=False, verbose_alarms=False, **options):
        offers = load_offers()
        plan = plan_groups(offers)
        try:
            with transaction.atomic():
                stats = apply_plan(plan)
                if dry_run:
                    raise DryRun
        except DryRun:
            pass

        grouped = sum(len(g['codes']) for g in plan.groups.values())
        out = self.stdout
        out.write(f"Ofertas leídas: {len(offers)} ({sum(1 for o in offers if o.mpn)} con MPN)")
        out.write(f"Grupos: {len(plan.groups)} · ofertas agrupadas: {grouped}")
        out.write(
            f"Cambios{' (simulados)' if dry_run else ''}: {stats['groups_created']} grupos nuevos, "
            f"{stats['products_assigned']} asignados, {stats['products_released']} liberados, "
            f"{stats['groups_deleted']} grupos borrados"
        )
        out.write(f"Alarmas de precio (R5, revisar a mano): {len(plan.price_alarms)}")
        out.write(f"Duplicados en una tienda (R6): {len(plan.duplicates)} · conflictos: {len(plan.conflicts)}")
        if verbose_alarms:
            for mpn, code, price, cheapest in plan.price_alarms:
                out.write(f"  alarma {mpn}: {code} S/ {price} vs. más barato S/ {cheapest}")
            for mpn, dropped, kept in plan.duplicates:
                out.write(f"  duplicado {mpn}: {dropped} fuera, queda {kept}")
            for mpn, reason in plan.conflicts:
                out.write(f"  conflicto {mpn}: {reason}")
