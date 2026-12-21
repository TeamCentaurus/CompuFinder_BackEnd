"""
Agrupado de ofertas por modelo (spec producto-agrupado R2–R9).

`plan_groups()` calcula el estado deseado en memoria (sin tocar la base) y `apply_plan()` lo escribe. El comando
`manage.py agrupar_productos` los une; separarlos permite `--dry-run` y tests directos.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction

from .catalog import catalog_queryset
from .models import Product, ProductGroup

MIN_MPN_LENGTH = 5            # R2
MIN_CONTAINED_MPN_LENGTH = 8  # R4, D2
PRICE_ALARM_RATIO = Decimal('1.40')  # R5, D3: más de 40 % sobre el más barato del grupo

# R2: cómo publica cada tienda el código de fabricante, por slug de la tienda.
MPN_PATTERNS = {
    'cyccomputer': re.compile(r'\(PN:\s*([^)]+)\)', re.IGNORECASE),
    'impacto': re.compile(r'\(([A-Za-z0-9][A-Za-z0-9\-\./ ]{4,})\)'),
}


def normalize(text):
    """Minúsculas y solo letras y números: `BX-80715-12700KF` → `bx8071512700kf`."""
    return re.sub(r'[^a-z0-9]', '', (text or '').lower())


def extract_mpn(store_slug, name, mpn=None):
    """
    MPN normalizado, o `None` (R2, B3, B4). Spec mpn-producto R5: si la columna `mpn` (la que publica la tienda) tiene
    un valor válido, manda; si no, respaldo: la regex del nombre de esa tienda (filas viejas).
    """
    column = normalize(mpn)
    if len(column) >= MIN_MPN_LENGTH:
        return column
    pattern = MPN_PATTERNS.get(store_slug)
    if not pattern or not name:
        return None
    match = pattern.search(name)
    if not match:
        return None
    mpn = normalize(match.group(1))
    return mpn if len(mpn) >= MIN_MPN_LENGTH else None


@dataclass
class Offer:
    code: str
    company_id: int
    store: str
    brand_id: int
    category_id: int
    name: str
    price_pen: Decimal
    is_current: bool
    group_id: int | None
    group_locked: bool
    mpn: str | None = None
    nname: str = ''


@dataclass
class Plan:
    groups: dict = field(default_factory=dict)          # mpn → {'brand_id', 'category_id', 'codes': set}
    price_alarms: list = field(default_factory=list)    # (mpn, code, price, cheapest)
    duplicates: list = field(default_factory=list)      # (mpn, code descartado, code elegido)
    conflicts: list = field(default_factory=list)       # (mpn, motivo)


def load_offers():
    rows = catalog_queryset().values(
        'code', 'company_id', 'company__slug', 'brand_id', 'category_id', 'name', 'price_pen', 'is_current',
        'group_id', 'group_locked', 'mpn',
    )
    offers = []
    for r in rows:
        offer = Offer(
            code=r['code'], company_id=r['company_id'], store=r['company__slug'] or '', brand_id=r['brand_id'],
            category_id=r['category_id'], name=r['name'] or '', price_pen=r['price_pen'],
            is_current=r['is_current'], group_id=r['group_id'], group_locked=r['group_locked'],
        )
        offer.mpn = extract_mpn(offer.store, offer.name, r['mpn'])
        offer.nname = normalize(offer.name)
        offers.append(offer)
    return offers


def _best(a, b):
    """R6: entre dos ofertas de la misma tienda, la vigente con menor precio (desempate por code)."""
    return min(a, b, key=lambda o: (not o.is_current, o.price_pen, o.code))


def plan_groups(offers):
    plan = Plan()
    free = [o for o in offers if not o.group_locked]  # R8

    # R3: candidatos por MPN exacto, misma marca y categoría.
    by_key = defaultdict(list)
    for o in free:
        if o.mpn:
            by_key[(o.mpn, o.brand_id, o.category_id)].append(o)

    # Un MPN con dos marcas/categorías distintas: se queda la combinación con más tiendas, el resto se informa.
    by_mpn = defaultdict(list)
    for key in by_key:
        by_mpn[key[0]].append(key)
    for mpn, keys in by_mpn.items():
        if len(keys) > 1:
            keys.sort(key=lambda k: (-len({o.company_id for o in by_key[k]}), k[1], k[2]))
            for loser in keys[1:]:
                plan.conflicts.append((mpn, f'marca/categoría distinta en {sorted(o.code for o in by_key[loser])}'))
                del by_key[loser]

    # R4: contención para ofertas sin MPN propio (p. ej. Sercoplus): el MPN del grupo aparece en su nombre.
    long_keys = defaultdict(list)
    for key in by_key:
        if len(key[0]) >= MIN_CONTAINED_MPN_LENGTH:
            long_keys[(key[1], key[2])].append(key)
    for o in free:
        if o.mpn:
            continue
        matches = [k for k in long_keys.get((o.brand_id, o.category_id), []) if k[0] in o.nname]
        if not matches:
            continue
        matches.sort(key=lambda k: -len(k[0]))
        if len(matches) > 1 and len(matches[0][0]) == len(matches[1][0]):
            plan.conflicts.append((matches[0][0], f'{o.code} contiene varios MPN del mismo largo'))
            continue
        by_key[matches[0]].append(o)

    for (mpn, brand_id, category_id), members in sorted(by_key.items()):
        # R6: una oferta por tienda.
        per_store = {}
        for o in sorted(members, key=lambda o: o.code):
            if o.company_id in per_store:
                kept = _best(per_store[o.company_id], o)
                dropped = o if kept is per_store[o.company_id] else per_store[o.company_id]
                plan.duplicates.append((mpn, dropped.code, kept.code))
                per_store[o.company_id] = kept
            else:
                per_store[o.company_id] = o
        chosen = list(per_store.values())

        # R5: alarma de precio respecto del más barato.
        if len(chosen) >= 2:
            cheapest = min(o.price_pen for o in chosen)
            limit = cheapest * PRICE_ALARM_RATIO
            for o in [o for o in chosen if o.price_pen > limit]:
                plan.price_alarms.append((mpn, o.code, o.price_pen, cheapest))
            chosen = [o for o in chosen if o.price_pen <= limit]

        # R7: grupos de 2 o más tiendas.
        if len(chosen) >= 2:
            plan.groups[mpn] = {'brand_id': brand_id, 'category_id': category_id,
                                'codes': {o.code for o in chosen}}
    return plan


@transaction.atomic
def apply_plan(plan):
    """Escribe el plan (R8, R9). Devuelve conteos de cambios; si no hay cambios, todos en 0 (idempotente)."""
    stats = {'groups_created': 0, 'products_assigned': 0, 'products_released': 0, 'groups_deleted': 0}
    existing = {g.mpn: g for g in ProductGroup.objects.filter(mpn__in=list(plan.groups))}
    desired_group_of = {}
    for mpn, spec in plan.groups.items():
        group = existing.get(mpn)
        if group is None:
            group = ProductGroup.objects.create(mpn=mpn, brand_id=spec['brand_id'], category_id=spec['category_id'])
            stats['groups_created'] += 1
        for code in spec['codes']:
            desired_group_of[code] = group.pk

    # Solo se tocan productos no fijados.
    for code, group_id in Product.objects.filter(group_locked=False).values_list('code', 'group_id'):
        target = desired_group_of.get(code)
        if group_id != target:
            Product.objects.filter(code=code).update(group_id=target)
            stats['products_assigned' if target else 'products_released'] += 1

    # R9: grupos con menos de 2 productos y sin productos fijados se borran.
    for group in ProductGroup.objects.all():
        members = list(group.products.values_list('group_locked', flat=True))
        if len(members) < 2 and not any(members):
            group.products.update(group=None)
            group.delete()
            stats['groups_deleted'] += 1
    return stats
