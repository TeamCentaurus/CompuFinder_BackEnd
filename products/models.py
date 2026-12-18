from django.db import models
from django.db.models import Value
from django.db.models.functions import Now
from django.utils import timezone
# from django.contrib.postgres.indexes import GinIndex


BASE_CURRENCIES = [('USD', 'US$'), ('PEN', 'S/')]
USD_SOURCES = [('store', 'Publicado por la tienda'), ('fx', 'Calculado con el tipo de cambio')]


def fx_fields_constraint(prefix):
    """Spec moneda-usd D4/B1: `price_usd_source='fx'` exige `fx_rate` y `fx_date`; y la fuente solo vale store|fx."""
    return [
        models.CheckConstraint(condition=models.Q(price_usd_source__in=['store', 'fx']),
                               name=f'{prefix}_price_usd_source_check'),
        models.CheckConstraint(
            condition=~models.Q(price_usd_source='fx') | (models.Q(fx_rate__isnull=False)
                                                           & models.Q(fx_date__isnull=False)),
            name=f'{prefix}_fx_requires_rate_check'),
    ]


class Company(models.Model):
    name = models.CharField(max_length= 100, unique=True)
    # Slug estable para las URLs del front (B-64). Nullable: Airflow inserta solo `name` y el trigger de la
    # migración 0003 lo completa en PostgreSQL. No cambia si cambia `name` (spec catalogo-acceso-y-taxonomia R6).
    slug = models.SlugField(max_length=120, unique=True, null=True, blank=True)
    # Moneda en la que la tienda fija el precio (spec moneda-usd D1, R4). La fija el backend a mano (migración de
    # datos o admin); las estadísticas de 90 días se calculan en esta moneda. `db_default`: el scraper inserta
    # tiendas con SQL sin enviarla (ADR 0006).
    price_base_currency = models.CharField(max_length=3, choices=BASE_CURRENCIES, default='USD', db_default='USD')

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(price_base_currency__in=['USD', 'PEN']),
                                   name='company_price_base_currency_check'),
        ]

    def __str__(self) -> str:
        return self.name
    
class Brand(models.Model):
    name = models.CharField(max_length= 100, unique=True)
    # Slug estable para las URLs del front (B-64). Nullable: Airflow inserta solo `name` y el trigger de la
    # migración 0003 lo completa en PostgreSQL. No cambia si cambia `name` (spec catalogo-acceso-y-taxonomia R6).
    slug = models.SlugField(max_length=120, unique=True, null=True, blank=True)

    def __str__(self):
        return f'{self.name}'
    
class Category(models.Model):
    name = models.CharField(max_length= 100, unique=True)
    # Slug estable para las URLs del front (B-64). Nullable: Airflow inserta solo `name` y el trigger de la
    # migración 0003 lo completa en PostgreSQL. No cambia si cambia `name` (spec catalogo-acceso-y-taxonomia R6).
    slug = models.SlugField(max_length=120, unique=True, null=True, blank=True)

    def __str__(self):
        return f'{self.name}'
    
class Product(models.Model):
    code = models.CharField(max_length= 50, unique=True,primary_key=True)
    company = models.ForeignKey('products.Company', on_delete=models.CASCADE, related_name='Product')
    brand = models.ForeignKey('products.Brand', on_delete=models.CASCADE, related_name='Product')
    category = models.ForeignKey('products.Category', on_delete=models.CASCADE, related_name='Product')
    name = models.CharField(max_length= 200,null=True, blank=True)
    link = models.CharField(max_length= 300, null=True, blank=True)
    image = models.CharField(max_length= 300, null=True, blank=True)
    price_usd = models.DecimalField(decimal_places = 2, max_digits=10)
    price_pen =models.DecimalField(decimal_places = 2, max_digits=10)
    # Origen del US$ (spec moneda-usd R2, R3, §4.1). El scraper las escribe; `db_default` para el upsert sin ellas.
    price_usd_source = models.CharField(max_length=5, choices=USD_SOURCES, default='store', db_default='store')
    fx_rate = models.DecimalField(decimal_places=4, max_digits=8, null=True, blank=True)
    fx_date = models.DateField(null=True, blank=True)
    discount_status = models.BooleanField(null=True, blank=True)
    discount = models.DecimalField(decimal_places = 2, max_digits=10,null=True, blank=True)
    stock = models.IntegerField(null=True, blank=True)
    datetime_scraper = models.DateTimeField(null=True, blank=True)
    # Modelo al que pertenece la oferta (spec producto-agrupado). Lo escribe `manage.py agrupar_productos` o el
    # admin. Nullable y `group_locked` con default en la base: el upsert de Airflow no los envía ni los pisa.
    group = models.ForeignKey('products.ProductGroup', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='products')
    # Corrección manual (R8): el comando no toca productos fijados.
    group_locked = models.BooleanField(default=False, db_default=False)

    def __str__(self):
        return f'{self.name} | {self.category} | {self.brand} | {self.company}'
    
    class Meta:
       indexes = [
           models.Index(fields=['code'], name='product_code_index'),
           models.Index(fields=['company'], name='product_company_index'),
           models.Index(fields=['brand'], name='product_brand_index'),
           models.Index(fields=['category'], name='product_category_index'),
           # Último scrape de cada tienda para la vigencia (spec products-list-v2 R3)
           models.Index(fields=['company', 'datetime_scraper'], name='product_company_scraper_index'),
       ]
       constraints = fx_fields_constraint('product')
       # Búsqueda (spec products-list-v2 R9, R10): índice GIN trigram sobre lower(products_unaccent(name)),
       # creado con SQL en la migración 0004 (Django no expresa índices sobre funciones propias con opclass).
       # GinIndex(fields=['name'], name='product_name_trigram_index'), # habilitar en postgrest CREATE EXTENSION IF NOT EXISTS pg_trgm;
       # El índice trigram es especialmente útil cuando los usuarios buscan coincidencias parciales LIKE o ILIKE
    

class ProductGroup(models.Model):
    """
    Un modelo vendido por varias tiendas (spec producto-agrupado). Cada oferta es un `Product` con `group` = este.
    `mpn` es el código de fabricante normalizado; `null` en grupos creados a mano desde el admin.
    """
    mpn = models.CharField(max_length=80, unique=True, null=True, blank=True)
    brand = models.ForeignKey('products.Brand', on_delete=models.PROTECT, related_name='groups')
    category = models.ForeignKey('products.Category', on_delete=models.PROTECT, related_name='groups')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.mpn or f"manual-{self.pk}"} | {self.brand} | {self.category}'


class OfferClick(models.Model):
    """Salida a una tienda desde `/ir/[offerId]` (spec producto-agrupado R14). Sin datos personales."""
    offer = models.ForeignKey('products.Product', on_delete=models.CASCADE, to_field='code', db_column='code',
                              related_name='clicks')
    company = models.ForeignKey('products.Company', on_delete=models.CASCADE, related_name='clicks')
    clicked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['offer', 'clicked_at'], name='offerclick_code_clicked_index')]


class Stock(models.Model):
    code = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='Stock', to_field='code', db_column='code', default='999999999')
    stock = models.IntegerField(null=True, blank=True)
    datetime_scraper = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.code_id} | {self.stock}'
    
    class Meta:
        indexes = [
            models.Index(fields=['code'], name='stock_code_index'),
            models.Index(fields=['datetime_scraper'], name='stock_datetime_scraper_index'),
        ]
    
class Price(models.Model):
    code = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='Price', to_field='code', db_column='code', default='999999999')
    price_usd = models.DecimalField(decimal_places = 2, max_digits=10)
    price_pen =models.DecimalField(decimal_places = 2, max_digits=10)
    # Origen del US$ (spec moneda-usd R2, R3, §4.1). El scraper las escribe; `db_default` para el upsert sin ellas.
    price_usd_source = models.CharField(max_length=5, choices=USD_SOURCES, default='store', db_default='store')
    fx_rate = models.DecimalField(decimal_places=4, max_digits=8, null=True, blank=True)
    fx_date = models.DateField(null=True, blank=True)
    discount = models.DecimalField(decimal_places = 2, max_digits=10,null=True, blank=True)
    datetime_scraper = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.code_id} | {self.price_usd} | {self.price_pen}'
    
    class Meta:
        indexes = [
            models.Index(fields=['code'], name='price_code_index'),
            models.Index(fields=['datetime_scraper'], name='price_datetime_scraper_index'),
            # Historial de un producto por rango y cálculo de estadísticas (spec estadisticas-precio §3)
            models.Index(fields=['code', 'datetime_scraper'], name='price_code_datetime_index'),
        ]
        constraints = fx_fields_constraint('price')


class ScrapeRun(models.Model):
    """
    Una corrida diaria del scraper (spec carga-scraper §3.2, R9, R10). La crea y la cierra el scraper con SQL
    (`started_at`, `loaded_at`, `status`, `stores`); `finished_at` lo pone el backend al cerrar el pipeline
    (`cerrar_corrida`). `scrape-status/` entrega el `finished_at` de la última corrida `ok` o `partial`.
    """
    STATUSES = [('running', 'running'), ('ok', 'ok'), ('partial', 'partial'), ('failed', 'failed')]

    started_at = models.DateTimeField()  # = `datetime_scraper` de las filas de la corrida
    loaded_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default='running', db_default='running')
    # {"004": {"status": "ok", "products": 1294}, "001": {"status": "error", "error": "TipoCambioVencido"}}
    stores = models.JSONField(default=dict, db_default=Value({}, output_field=models.JSONField()))

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=['running', 'ok', 'partial', 'failed']),
                                   name='scraperun_status_check'),
        ]

    def __str__(self):
        return f'{self.pk} | {self.started_at:%Y-%m-%d %H:%M} | {self.status}'


class ExchangeRate(models.Model):
    """
    Tipo de cambio SUNAT del día (spec moneda-usd D5). Lo crea el backend y lo escribe el scraper con SQL
    (`INSERT … ON CONFLICT (date) DO UPDATE`); el backend no la lee en la API. `fetched_at` tiene default en la base.
    """
    date = models.DateField(primary_key=True)  # día de Lima al que corresponde el TC
    sell_rate = models.DecimalField(decimal_places=4, max_digits=8)  # S/ por US$, TC venta (el que usa R3)
    buy_rate = models.DecimalField(decimal_places=4, max_digits=8, null=True, blank=True)  # TC compra
    source = models.CharField(max_length=30, default='sunat', db_default='sunat')
    fetched_at = models.DateTimeField(db_default=Now())

    def __str__(self):
        return f'{self.date} | {self.sell_rate}'


class PriceStats(models.Model):
    """
    Estadísticas de precio por producto, **en la moneda base de su tienda** (spec moneda-usd R4–R6; antes, spec
    estadisticas-precio enmienda §9b, solo US$).

    Lee la vista materializada `products_pricestats` (migraciones 0005, 0007 y 0009). Django no la gestiona: se recalcula
    con `manage.py refrescar_estadisticas` (o el `REFRESH` que ejecute Airflow). Un producto insertado después del
    último refresco no tiene fila (los campos llegan `null` a la API).
    """
    code = models.OneToOneField('products.Product', on_delete=models.DO_NOTHING, primary_key=True,
                                to_field='code', db_column='code', related_name='stats')
    # moneda-usd R4–R6: estadísticas en la moneda base de la tienda; los campos de la otra moneda van null.
    stats_currency = models.CharField(max_length=3, null=True)
    price_min_90d_pen = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_max_90d_pen = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_avg_90d_pen = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_prev_day_pen = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_change_1d_pen = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_change_1d_pct = models.DecimalField(decimal_places=2, max_digits=7, null=True)
    price_min_90d_usd = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_max_90d_usd = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_avg_90d_usd = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_days_90d = models.IntegerField(null=True)
    price_prev_day_usd = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    price_change_1d_usd = models.DecimalField(decimal_places=2, max_digits=10, null=True)
    first_seen_at = models.DateTimeField(null=True)
    # home-precios D1: último día (Lima) en que la tienda cambió el precio en US$; null si nunca cambió.
    price_last_changed_at = models.DateField(null=True)
    computed_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'products_pricestats'