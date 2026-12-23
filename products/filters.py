from django_filters import rest_framework as filters
from .models import Product

class ProductNameFilter(filters.FilterSet):
    name = filters.CharFilter(field_name='name', lookup_expr='icontains')

    class Meta:
        model = Product
        fields = ['name']

# ---------------------------------------------------------------------------------------------------------------
# Catálogo v2 (spec products-list-v2 R6–R9, R14; parámetros en §3)
# ---------------------------------------------------------------------------------------------------------------

from decimal import Decimal

from django import forms
from django.conf import settings
from django.db.models import Q

from .catalog import (
    PRICE_VERDICTS,
    best_offer_condition,
    normalize_query,
    search_text,
    similarity,
    with_price_verdict,
)

TRUE_FALSE = (('true', 'true'), ('false', 'false'))


class CharInFilter(filters.BaseInFilter, filters.CharFilter):
    """Varios valores separados por coma: `brand=asus,msi` (OR)."""


class VerdictListField(forms.CharField):
    """`low,best`. El parámetro presente y vacío, o con un valor desconocido, es inválido (filtros-home R6, B3)."""

    def to_python(self, value):
        if value is None:  # parámetro ausente
            return None
        verdicts = value.split(',')
        if not set(verdicts) <= set(PRICE_VERDICTS):
            raise forms.ValidationError(f'Valores permitidos: {", ".join(PRICE_VERDICTS)}.')
        return verdicts


class VerdictFilter(filters.Filter):
    field_class = VerdictListField


class CatalogFilter(filters.FilterSet):
    category = CharInFilter(field_name='category__slug', lookup_expr='in')
    brand = CharInFilter(field_name='brand__slug', lookup_expr='in')
    company = CharInFilter(field_name='company__slug', lookup_expr='in')
    price_pen__gte = filters.NumberFilter(field_name='price_pen', lookup_expr='gte')
    price_pen__lte = filters.NumberFilter(field_name='price_pen', lookup_expr='lte')
    # Moneda principal US$ (products-list-v2 §9b, C2)
    price_usd__gte = filters.NumberFilter(field_name='price_usd', lookup_expr='gte')
    price_usd__lte = filters.NumberFilter(field_name='price_usd', lookup_expr='lte')
    # moneda-usd R8 (B-88): "Bajaron hoy" = vigentes con baja de al menos PRICE_DROP_MIN_PCT % vs. ayer.
    price_drop = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_price_drop')
    at_min_90d = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_at_min_90d')  # home-precios R2
    # filtros-home (B-90 a B-92)
    price_verdict = VerdictFilter(method='filter_price_verdict', required=False)
    price_drop_min_pct = filters.NumberFilter(method='filter_price_drop_min_pct', min_value=Decimal('0.5'),
                                              max_value=Decimal('100'), decimal_places=2)
    best_offer = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_best_offer')
    # ChoiceFilter y no BooleanFilter: un valor inválido (`in_stock=talvez`) debe dar 400 (B8), no ignorarse.
    in_stock = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_in_stock')
    has_discount = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_has_discount')
    search = filters.CharFilter(method='filter_search', min_length=2, max_length=100)
    exclude = CharInFilter(field_name='code', lookup_expr='in', exclude=True)
    include_stale = filters.ChoiceFilter(choices=TRUE_FALSE, method='filter_include_stale')

    class Meta:
        model = Product
        fields = []

    def filter_in_stock(self, queryset, name, value):
        return queryset.filter(in_stock=(value == 'true'))

    def filter_price_drop(self, queryset, name, value):
        dropped = Q(is_current=True, stats__price_change_1d_pct__lte=-settings.PRICE_DROP_MIN_PCT)
        return queryset.filter(dropped) if value == 'true' else queryset.exclude(dropped)

    def filter_at_min_90d(self, queryset, name, value):
        return queryset.filter(at_min_90d=(value == 'true'))

    def filter_price_verdict(self, queryset, name, value):
        return with_price_verdict(queryset).filter(verdict__in=value)

    def filter_price_drop_min_pct(self, queryset, name, value):
        # filtros-home R3: sin día anterior (`price_change_1d_pct` nulo) no entra.
        return queryset.filter(is_current=True, stats__price_change_1d_pct__lte=-value)

    def filter_best_offer(self, queryset, name, value):
        best = best_offer_condition()
        return queryset.filter(best) if value == 'true' else queryset.exclude(best)

    def filter_has_discount(self, queryset, name, value):
        # R6: con descuento = discount_status true y discount < 0 (fracción negativa).
        with_discount = Q(discount_status=True, discount__lt=0)
        return queryset.filter(with_discount) if value == 'true' else queryset.exclude(with_discount)

    def filter_search(self, queryset, name, value):
        # R9: cada palabra en el nombre del producto o en el de la marca, sin mayúsculas ni tildes.
        text = normalize_query(value)
        queryset = queryset.annotate(
            search_name=search_text('name'),
            search_brand=search_text('brand__name'),
        )
        for word in text.split():
            queryset = queryset.filter(Q(search_name__contains=word) | Q(search_brand__contains=word))
        # R10: relevancia, la usa CatalogOrderingFilter cuando no hay `ordering`.
        return queryset.annotate(search_rank=similarity(search_text('name'), text))

    def filter_include_stale(self, queryset, name, value):
        return queryset  # se aplica en filter_queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        # R3: la lista solo trae vigentes, salvo include_stale=true.
        if self.form.cleaned_data.get('include_stale') != 'true':
            queryset = queryset.filter(is_current=True)
        return queryset
