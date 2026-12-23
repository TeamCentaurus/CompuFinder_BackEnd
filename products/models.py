from django.db import models
from django.db.models import Value
from django.db.models.functions import Now
from django.utils import timezone
from rest_framework_api_key.models import AbstractAPIKey
# from django.contrib.postgres.indexes import GinIndex


BASE_CURRENCIES = [('USD', 'US$'), ('PEN', 'S/')]
GROUP_SOURCES = [('mpn', 'Código de fabricante'), ('llm', 'LLM'), ('manual', 'Manual (admin)')]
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
    # URL de la imagen en la tienda (spec imagenes-s3 D1): `image` pasa a guardar la URL de la CDN. Lo escribe el
    # scraper; nullable para el upsert con SQL (ADR 0006).
    image_source = models.CharField(max_length=300, null=True, blank=True)
    # MPN tal como lo publica la tienda, sin normalizar (spec mpn-producto R2). Lo escribe el scraper; nullable (ADR 0006).
    mpn = models.CharField(max_length=80, null=True, blank=True)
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
    # Modelo al que pertenece la oferta (spec producto-agrupado). Lo escribe el scraper (`homologar`) o el admin
    # (y `manage.py agrupar_productos` en uso manual). Nullable y `group_locked` con default en la base: el upsert de Airflow no los envía ni los pisa.
    group = models.ForeignKey('products.ProductGroup', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='products')
    # Corrección manual (R8): el comando no toca productos fijados.
    group_locked = models.BooleanField(default=False, db_default=False)
    # Quién decidió el grupo (spec homologacion-productos D2): mpn | llm | manual. Lo escribe el scraper
    # (`homologar`) y el admin (`manual`); nullable para el upsert con SQL (ADR 0006).
    group_source = models.CharField(max_length=10, choices=GROUP_SOURCES, null=True, blank=True)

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
       constraints = fx_fields_constraint('product') + [
           models.CheckConstraint(condition=models.Q(group_source__isnull=True)
                                  | models.Q(group_source__in=['mpn', 'llm', 'manual']),
                                  name='product_group_source_check'),
       ]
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
    # Nombre único del producto homologado (homologacion-productos D7): lo pone el scraper al crear el grupo y se edita
    # en el admin. NULL = todavía sin nombre. Sin default: el scraper escribe con SQL.
    name = models.CharField(max_length=200, null=True, blank=True)
    brand = models.ForeignKey('products.Brand', on_delete=models.PROTECT, related_name='groups')
    category = models.ForeignKey('products.Category', on_delete=models.PROTECT, related_name='groups')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.name or self.mpn or f"manual-{self.pk}"} | {self.brand} | {self.category}'


class MatchDecision(models.Model):
    """
    Caché de decisiones del LLM en la homologación (spec homologacion-productos D3, R8). El scraper escribe un
    registro por par (oferta, candidato) con SQL (upsert); el backend solo lo muestra en el admin.

    Un par no se vuelve a preguntar mientras `name_hash` y `mpn` de ambos no cambien (R8, B5): la oferta se
    reevalúa si el hash del nombre o el MPN de cualquiera de los dos difieren de lo guardado.
    """
    offer = models.ForeignKey('products.Product', on_delete=models.CASCADE, to_field='code', db_column='offer_code',
                              related_name='match_decisions')
    candidate = models.ForeignKey('products.Product', on_delete=models.CASCADE, to_field='code',
                                  db_column='candidate_code', related_name='+')
    match = models.BooleanField()
    confidence = models.DecimalField(decimal_places=3, max_digits=4)  # 0–1
    model = models.CharField(max_length=80)
    reason = models.CharField(max_length=300, blank=True, default='', db_default='')
    # Foto de lo que se juzgó, para invalidar (R8): sha256 hex del nombre normalizado y MPN crudo, de cada lado.
    offer_name_hash = models.CharField(max_length=64)
    candidate_name_hash = models.CharField(max_length=64)
    offer_mpn = models.CharField(max_length=80, null=True, blank=True)
    candidate_mpn = models.CharField(max_length=80, null=True, blank=True)
    decided_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['offer', 'candidate'], name='matchdecision_pair_unique'),
            models.CheckConstraint(condition=models.Q(confidence__gte=0) & models.Q(confidence__lte=1),
                                   name='matchdecision_confidence_check'),
        ]
        indexes = [models.Index(fields=['candidate'], name='matchdecision_candidate_index')]

    def __str__(self):
        return f'{self.offer_id} ~ {self.candidate_id} | {self.match} ({self.confidence})'


class ApiKey(AbstractAPIKey):
    """
    Clave de un cliente de `/api/v1/` (spec api-keys, BE-067). Solo se guarda el hash (sha512 de la clave, que es de
    alta entropía); la clave completa se muestra una vez al crearla. `revoked` y `expiry_date` son los de la librería
    `djangorestframework-api-key` (D1), equivalentes al `is_active`/`expires_at` del borrador de la spec.
    """
    TIERS = [('first-party', 'first-party'), ('external', 'external')]

    tier = models.CharField(max_length=20, choices=TIERS, default='external', db_default='external')
    # R6: se actualiza como máximo una vez por minuto.
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta(AbstractAPIKey.Meta):
        abstract = False
        constraints = [
            models.CheckConstraint(condition=models.Q(tier__in=['first-party', 'external']),
                                   name='apikey_tier_check'),
        ]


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