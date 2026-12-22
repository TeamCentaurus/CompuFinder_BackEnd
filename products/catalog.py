"""
Queryset y orden del catálogo v2 (specs products-list-v2 y estadisticas-precio).

Todo lo que la lista y el detalle calculan por producto sale de anotaciones en una sola consulta (sin N+1):
vigencia, stock, descuento y las estadísticas de la vista `products_pricestats`.
"""
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.db.models import (
    BooleanField,
    Case,
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    FloatField,
    Func,
    OuterRef,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Lower
from rest_framework.filters import OrderingFilter

from .models import Product

# R3 (products-list-v2, D2): vigente si se vio a menos de 20 h del último scrape de su tienda.
CURRENT_WINDOW = timedelta(hours=20)


class Unaccent(Func):
    """`products_unaccent(text)`: envoltorio IMMUTABLE de `unaccent` (migración 0004), el mismo del índice GIN."""

    function = 'products_unaccent'


def search_text(expression):
    """Texto comparable para la búsqueda: `lower(products_unaccent(x))`, igual que el índice trigram."""
    return Lower(Unaccent(expression))


def normalize_query(text):
    """Lo mismo que `lower(unaccent())`, en Python, para el texto que escribe el usuario (R9)."""
    decomposed = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


def _store_last_scrape():
    """Último `datetime_scraper` de la tienda de la fila exterior."""
    return (
        Product.objects.filter(company=OuterRef('company'), datetime_scraper__isnull=False)
        .order_by('-datetime_scraper')
        .values('datetime_scraper')[:1]
    )


def _group_stores_with_stock():
    """producto-agrupado R12: tiendas distintas del grupo con oferta vigente y stock > 0."""
    return (
        Product.objects.filter(group=OuterRef('group'), stock__gt=0)
        .annotate(store_last=Subquery(_store_last_scrape()))
        .filter(datetime_scraper__gte=F('store_last') - CURRENT_WINDOW)
        .order_by()
        .values('group')
        .annotate(n=Count('company', distinct=True))
        .values('n')
    )


def with_is_current(queryset):
    """Anota `is_current` (R3): la única definición de "vigente", para el catálogo y los conteos de taxonomía."""
    return queryset.annotate(store_last_scrape=Subquery(_store_last_scrape())).annotate(
        is_current=Case(
            When(datetime_scraper__gte=F('store_last_scrape') - CURRENT_WINDOW, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


def catalog_queryset():
    """Productos con `is_current`, `in_stock` y estadísticas (R3, R4 de products-list-v2; §3 de estadisticas-precio)."""
    return (
        with_is_current(Product.objects.select_related('category', 'brand', 'company', 'stats'))
        .annotate(
            # R4 y D3: `stock` NULL cuenta como sin stock.
            in_stock=Case(
                When(is_current=True, stock__gt=0, then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            )
        )
        .annotate(
            # home-precios R1 (D1) en la moneda de estadística (moneda-usd R4, B-28): en su mínimo de 90 días, con
            # variación y 7 días o más de historial. Sin fila de estadísticas (`stats_currency` null) no se cumple.
            at_min_90d=Case(
                When(
                    is_current=True,
                    stats__stats_currency='USD',
                    price_usd__lte=F('stats__price_min_90d_usd'),
                    stats__price_max_90d_usd__gt=F('stats__price_min_90d_usd'),
                    stats__price_days_90d__gte=7,
                    then=Value(True),
                ),
                When(
                    is_current=True,
                    stats__stats_currency='PEN',
                    price_pen__lte=F('stats__price_min_90d_pen'),
                    stats__price_max_90d_pen__gt=F('stats__price_min_90d_pen'),
                    stats__price_days_90d__gte=7,
                    then=Value(True),
                ),
                default=Value(False),
                output_field=BooleanField(),
            )
        )
        .annotate(
            stores_with_stock=Case(
                When(group__isnull=True, then=Case(When(in_stock=True, then=Value(1)), default=Value(0))),
                default=Coalesce(Subquery(_group_stores_with_stock()), Value(0)),
            )
        )
    )


def offer_ordering():
    """producto-agrupado R10: vigentes primero, luego con stock, luego precio y code."""
    return [F('is_current').desc(), F('in_stock').desc(), F('price_usd').asc(), F('code').asc()]


class CatalogOrderingFilter(OrderingFilter):
    """
    `ordering` del catálogo con nombres públicos (products-list-v2 R11–R13 y R11'; estadisticas-precio R8', R9;
    home-precios R3).

    `ordering_fields` explícitos; cada nombre se traduce a expresiones. Términos no permitidos se ignoran (B4).
    Sin términos válidos: relevancia si hay `search` (R10), si no `price_usd` (moneda principal, §9b). Siempre
    desempata por `code` (R12).
    """

    ordering_fields = ['price_usd', 'price_pen', 'name', 'discount', 'price_drop', 'created_at', 'below_avg']

    def get_valid_terms(self, request):
        params = request.query_params.get(self.ordering_param, '')
        allowed = set(self.ordering_fields)
        return [t.strip() for t in params.split(',') if t.strip().lstrip('-') in allowed]

    @staticmethod
    def expressions_for(term):
        descending = term.startswith('-')
        name = term.lstrip('-')
        if name in ('price_usd', 'price_pen'):
            return [F(name).desc() if descending else F(name).asc()]
        if name == 'name':
            return [F('name').desc(nulls_last=True) if descending else F('name').asc(nulls_last=True)]
        if name == 'discount':
            # R13: mayor descuento primero; sin descuento al final. `discount` es una fracción negativa (R5).
            order = F('discount_order').desc(nulls_last=True) if descending else F('discount_order').asc(nulls_last=True)
            return [order]
        if name == 'price_drop':
            # moneda-usd R8: `-price_drop` = mayor baja porcentual primero; sin baja (o null) al final, por precio.
            order = F('drop_order').asc(nulls_last=True) if descending else F('drop_order').desc(nulls_last=True)
            return [order, F('price_usd').asc()]
        if name == 'created_at':
            # R9: `created_at` = first_seen_at.
            field = F('stats__first_seen_at')
            return [field.desc(nulls_last=True) if descending else field.asc(nulls_last=True)]
        if name == 'below_avg':
            # home-precios R3: más lejos (por debajo) de su promedio de 90 días primero; sin datos al final.
            field = F('below_avg_pct')
            return [field.desc(nulls_last=True) if descending else field.asc(nulls_last=True)]
        return []

    def filter_queryset(self, request, queryset, view):
        terms = self.get_valid_terms(request)
        names = {t.lstrip('-') for t in terms}
        if 'discount' in names:
            queryset = queryset.annotate(discount_order=Case(
                When(discount_status=True, discount__isnull=False, then=-F('discount')),
                default=None,
                output_field=DecimalField(max_digits=10, decimal_places=2),
            ))
        if 'price_drop' in names:
            # moneda-usd R8, D2: por `price_change_1d_pct` (en la moneda de estadística); solo bajas de al menos
            # `PRICE_DROP_MIN_PCT` %. Lo demás (sin cambio, sube, menor al umbral, null) queda al final.
            queryset = queryset.annotate(drop_order=Case(
                When(is_current=True, stats__price_change_1d_pct__lte=-settings.PRICE_DROP_MIN_PCT,
                     then=F('stats__price_change_1d_pct')),
                default=None,
                output_field=DecimalField(max_digits=7, decimal_places=2),
            ))

        if 'below_avg' in names:
            # En la moneda de estadística (moneda-usd R4): (promedio - precio) / promedio.
            avg_usd, avg_pen = F('stats__price_avg_90d_usd'), F('stats__price_avg_90d_pen')
            queryset = queryset.annotate(below_avg_pct=Case(
                When(stats__stats_currency='USD', stats__price_avg_90d_usd__gt=0,
                     then=ExpressionWrapper((avg_usd - F('price_usd')) / avg_usd, output_field=FloatField())),
                When(stats__stats_currency='PEN', stats__price_avg_90d_pen__gt=0,
                     then=ExpressionWrapper((avg_pen - F('price_pen')) / avg_pen, output_field=FloatField())),
                default=None,
                output_field=FloatField(),
            ))

        ordering = [expr for term in terms for expr in self.expressions_for(term)]
        if not ordering:
            if 'search_rank' in queryset.query.annotations:
                ordering = [F('search_rank').desc(), F('price_usd').asc()]
            else:
                ordering = [F('price_usd').asc()]
        return queryset.order_by(*ordering, 'code')


def similarity(expression, text):
    """`similarity()` de pg_trgm (R10)."""
    return Func(expression, Value(text), function='similarity', output_field=FloatField())


SERIES_DAYS = 30  # home-precios R4
SERIES_MAX_LIMIT = 24  # home-precios R5

SERIES_SQL = """
SELECT d.code, d.day, d.price_usd, d.price_pen
  FROM (SELECT DISTINCT ON (code, day) code, day, price_usd, price_pen
          FROM (SELECT code,
                       (datetime_scraper AT TIME ZONE 'America/Lima')::date AS day,
                       price_usd,
                       price_pen,
                       datetime_scraper
                  FROM products_price
                 WHERE code = ANY(%s) AND datetime_scraper IS NOT NULL) AS p
         ORDER BY code, day, datetime_scraper DESC) AS d,
       (SELECT (max(datetime_scraper) AT TIME ZONE 'America/Lima')::date AS last_day FROM products_price) AS a
 WHERE d.day > a.last_day - %s AND d.day <= a.last_day
 ORDER BY d.code, d.day
"""


def price_series(codes):
    """home-precios R4, moneda-usd B-42: `{code: [{date, price_usd, price_pen}]}` de los 30 días hasta el último día con scrape, una consulta."""
    from django.db import connection

    series = {code: [] for code in codes}
    if not codes:
        return series
    with connection.cursor() as cursor:
        cursor.execute(SERIES_SQL, [list(codes), SERIES_DAYS])
        for code, day, price_usd, price_pen in cursor.fetchall():
            series[code].append({'date': day.isoformat(), 'price_usd': f'{price_usd:.2f}',
                                 'price_pen': f'{price_pen:.2f}'})
    return series
