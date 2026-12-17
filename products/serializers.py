from rest_framework import serializers
from .models import Product, Price, Stock, Company, Brand, Category

class SerializerProduct(serializers.ModelSerializer):
    code = serializers.CharField(max_length=20)
    company = serializers.CharField(max_length=100)
    brand = serializers.CharField(max_length=100)
    category = serializers.CharField(max_length=100)
    name = serializers.CharField(max_length=200)
    link = serializers.CharField(max_length=300)
    image = serializers.CharField(max_length=300)
    price_usd = serializers.FloatField()
    price_pen = serializers.FloatField()
    discount_status = serializers.BooleanField(default = False)
    discount = serializers.FloatField()
    stock = serializers.IntegerField()

    class Meta:
        model = Product
        fields = ('__all__')

class SerializerStocks(serializers.ModelSerializer):
    class Meta:
        model = Stock
        fields = ['code', 'stock', 'datetime_scraper']

class SerializerCompany(serializers.ModelSerializer):
    # `product_count` viene de `annotate(Count)` en la vista (R7): una sola consulta, sin N+1.
    product_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Company
        fields = ['id', 'name', 'slug', 'price_base_currency', 'product_count']

class SerializerBrand(serializers.ModelSerializer):
    # `product_count` viene de `annotate(Count)` en la vista (R7): una sola consulta, sin N+1.
    product_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Brand
        fields = ['id', 'name', 'slug', 'product_count']

class SerializerCategory(serializers.ModelSerializer):
    # `product_count` viene de `annotate(Count)` en la vista (R7): una sola consulta, sin N+1.
    product_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ['id', 'name', 'slug', 'product_count']

# ---------------------------------------------------------------------------------------------------------------
# Catálogo v2 (specs products-list-v2 §3 y estadisticas-precio §3)
# ---------------------------------------------------------------------------------------------------------------

from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ObjectDoesNotExist


def stats_decimal(source):
    """Campo de `products_pricestats`; `null` si el producto todavía no tiene fila (E10 de estadisticas-precio)."""
    return serializers.DecimalField(max_digits=10, decimal_places=2, source=f'stats.{source}', read_only=True,
                                    allow_null=True)


class SerializerTaxonomyRef(serializers.Serializer):
    """`{name, slug}` de categoría, marca o tienda (R2)."""
    name = serializers.CharField()
    slug = serializers.CharField()


class SerializerCompanyRef(SerializerTaxonomyRef):
    """`{name, slug, price_base_currency}` de la tienda embebida (moneda-usd §4.2, B-43)."""
    price_base_currency = serializers.CharField(read_only=True)


class PriceStatsFields(serializers.Serializer):
    """
    Estadísticas de 90 días y cambio del día (B-40, B-41) en la moneda de estadística de la tienda (moneda-usd R4–R6).
    Las usan el producto y cada oferta de `offers[]` (D8). Los campos de la otra moneda salen `null` (la vista ya los
    deja en `null`). `stats` viene por `select_related` (sin consultas extra).
    """
    stats_currency = serializers.CharField(source='stats.stats_currency', read_only=True, allow_null=True)
    price_min_90d_usd = stats_decimal('price_min_90d_usd')
    price_max_90d_usd = stats_decimal('price_max_90d_usd')
    price_avg_90d_usd = stats_decimal('price_avg_90d_usd')
    price_min_90d_pen = stats_decimal('price_min_90d_pen')
    price_max_90d_pen = stats_decimal('price_max_90d_pen')
    price_avg_90d_pen = stats_decimal('price_avg_90d_pen')
    price_days_90d = serializers.IntegerField(source='stats.price_days_90d', read_only=True, allow_null=True)
    price_change_1d_usd = serializers.SerializerMethodField()
    price_change_1d_pen = serializers.SerializerMethodField()
    price_change_1d_pct = serializers.SerializerMethodField()
    price_last_changed_at = serializers.DateField(source='stats.price_last_changed_at', read_only=True,
                                                  allow_null=True)
    at_min_90d = serializers.BooleanField(read_only=True)  # home-precios R1

    def _change(self, product, name, places, digits=10):
        # estadisticas-precio R6: un cambio de un producto no vigente no es "vs. ayer".
        try:
            change = getattr(product.stats, name)
        except ObjectDoesNotExist:
            return None
        if change is None or not getattr(product, 'is_current', False):
            return None
        return serializers.DecimalField(max_digits=digits, decimal_places=places).to_representation(change)

    def get_price_change_1d_usd(self, product):
        return self._change(product, 'price_change_1d_usd', 2)

    def get_price_change_1d_pen(self, product):
        return self._change(product, 'price_change_1d_pen', 2)

    def get_price_change_1d_pct(self, product):
        return self._change(product, 'price_change_1d_pct', 2, 7)


STATS_FIELDS = [
    'stats_currency', 'price_min_90d_usd', 'price_max_90d_usd', 'price_avg_90d_usd',
    'price_min_90d_pen', 'price_max_90d_pen', 'price_avg_90d_pen', 'price_days_90d',
    'price_change_1d_usd', 'price_change_1d_pen', 'price_change_1d_pct', 'price_last_changed_at', 'at_min_90d',
]


class SerializerProductV2(PriceStatsFields, serializers.ModelSerializer):
    """
    Producto de `products-list` y `product-detail`. Los montos salen como texto (`DecimalField`, R1).
    `is_current` e `in_stock` vienen anotados en el queryset (`products.catalog.catalog_queryset`).
    """
    category = SerializerTaxonomyRef(read_only=True)
    brand = SerializerTaxonomyRef(read_only=True)
    company = SerializerCompanyRef(read_only=True)
    image_url = serializers.CharField(source='image', read_only=True, allow_null=True)
    offer_url = serializers.CharField(source='link', read_only=True, allow_null=True)
    discount_pct = serializers.SerializerMethodField()
    in_stock = serializers.BooleanField(read_only=True)
    is_current = serializers.BooleanField(read_only=True)
    stores_with_stock = serializers.IntegerField(read_only=True)  # producto-agrupado R12
    # moneda-usd B-43: `store` | `fx` desde la columna; los soles siempre son de la tienda (R1).
    price_pen_source = serializers.SerializerMethodField()
    first_seen_at = serializers.DateTimeField(source='stats.first_seen_at', read_only=True, allow_null=True)

    class Meta:
        model = Product
        fields = [
            'code', 'name', 'category', 'brand', 'company', 'image_url', 'offer_url',
            'price_pen', 'price_usd', 'discount_pct', 'in_stock', 'stock', 'is_current', 'datetime_scraper',
            'stores_with_stock', 'price_pen_source', 'price_usd_source', 'fx_rate', 'fx_date',
            *STATS_FIELDS, 'first_seen_at',
        ]

    def get_discount_pct(self, product):
        # R5: `discount` es una fracción negativa (-0.14 = 14 % menos) → entero positivo, o null.
        if product.discount_status is not True or product.discount is None:
            return None
        return int((-product.discount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

    def get_price_pen_source(self, product):
        return price_source(product.price_pen)

    def to_representation(self, product):
        data = super().to_representation(product)
        series = self.context.get('series')
        if series is not None:  # home-precios R4, solo con include=series (E11)
            data['price_series_30d'] = series.get(product.code, [])
        return data


def price_source(amount):
    """home-precios R7: `store` si hay monto (las tiendas actuales publican ambas monedas), `null` si no."""
    return None if amount is None else 'store'


class SerializerOffer(PriceStatsFields, serializers.ModelSerializer):
    """
    Una fila de "Dónde comprarlo" (producto-agrupado §3). `offer_id` = `code` (R1). Trae las estadísticas de la propia
    oferta, en la moneda de estadística de su tienda (moneda-usd D8, BE-063).
    """
    offer_id = serializers.CharField(source='code', read_only=True)
    company = SerializerCompanyRef(read_only=True)
    in_stock = serializers.BooleanField(read_only=True)
    is_current = serializers.BooleanField(read_only=True)
    offer_url = serializers.CharField(source='link', read_only=True, allow_null=True)
    price_pen_source = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ['offer_id', 'company', 'price_pen', 'price_usd', 'price_pen_source', 'price_usd_source',
                  'fx_rate', 'fx_date', 'in_stock', 'stock', 'is_current', 'offer_url', 'datetime_scraper',
                  *STATS_FIELDS]

    def get_price_pen_source(self, offer):
        return price_source(offer.price_pen)


class SerializerProductDetail(SerializerProductV2):
    """Detalle: el producto + todas las ofertas de su grupo (R10) + `canonical_code` (R13).

    Las ofertas las arma la vista (una consulta) y llegan por `context['offers']`: el serializer no consulta.
    """
    canonical_code = serializers.SerializerMethodField()
    offers = serializers.SerializerMethodField()

    class Meta(SerializerProductV2.Meta):
        fields = SerializerProductV2.Meta.fields + ['canonical_code', 'offers']

    def get_offers(self, product):
        return SerializerOffer(self.context['offers'], many=True).data

    def get_canonical_code(self, product):
        return min(offer.code for offer in self.context['offers'])


class SerializerOfferLink(serializers.ModelSerializer):
    """`GET offers/<code>/` (B-51)."""
    offer_id = serializers.CharField(source='code', read_only=True)
    offer_url = serializers.CharField(source='link', read_only=True)
    company = SerializerTaxonomyRef(read_only=True)

    class Meta:
        model = Product
        fields = ['offer_id', 'offer_url', 'company']


class SerializerDailyPrice(serializers.Serializer):
    """Un punto por día de `prices/` (estadisticas-precio R10)."""
    date = serializers.DateField()
    price_pen = serializers.DecimalField(max_digits=10, decimal_places=2)
    price_usd = serializers.DecimalField(max_digits=10, decimal_places=2)
    price_usd_source = serializers.CharField()
    fx_rate = serializers.DecimalField(max_digits=8, decimal_places=4, allow_null=True)
    discount = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)


class SerializerPriceRange(serializers.Serializer):
    """Parámetros de `prices/` (R10, R11, B3–B5)."""
    code = serializers.CharField()
    desde = serializers.DateField(required=False)
    hasta = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs.get('desde') and attrs.get('hasta') and attrs['desde'] > attrs['hasta']:
            raise serializers.ValidationError({'desde': 'Debe ser anterior o igual a hasta.'})
        return attrs
