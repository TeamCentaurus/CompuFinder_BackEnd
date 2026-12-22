import hmac
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncDate
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import NotFound
from rest_framework.fields import DateTimeField
from rest_framework.filters import OrderingFilter
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .api_keys import ApiKeyAuthentication, ApiKeyRateThrottle
from .catalog import SERIES_MAX_LIMIT, CatalogOrderingFilter, catalog_queryset, offer_ordering, price_series, with_is_current
from .filters import CatalogFilter, ProductNameFilter
from .models import Brand, Category, Company, OfferClick, Price, Product, ScrapeRun, Stock
from .pipeline import CLOSABLE_STATUSES, RunInProgress, RunNotClosable, RunNotFound, close_run
from .serializers import (
    SerializerBrand,
    SerializerCategory,
    SerializerCompany,
    SerializerDailyPrice,
    SerializerOfferLink,
    SerializerPriceRange,
    SerializerProduct,
    SerializerProductDetail,
    SerializerProductV2,
    SerializerStocks,
)


class PublicCatalogMixin:
    """
    Catálogo de solo lectura y sin login de usuario (spec catalogo-acceso-y-taxonomia, R1/R2, H-01 del contrato).

    Spec api-keys (BE-067, D2): todo pedido necesita `X-Api-Key`; sin clave o con una inválida → 401 (el mismo mensaje
    en todos los casos). El JWT de usuario no se usa aquí (un `Authorization: Bearer` se ignora, B2). La cuota es por
    clave y según su `tier` (R3, D3); los 401 cuentan por IP con el límite `anon` (B4).
    """

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [AllowAny]  # la autenticación ya rechaza con 401 lo que no trae clave válida
    throttle_classes = [ApiKeyRateThrottle]


LIMA = ZoneInfo('America/Lima')
logger = logging.getLogger(__name__)


def wants_series(request):
    """home-precios R6: `include` acepta solo `series`; otros valores se ignoran."""
    return 'series' in request.query_params.get('include', '').split(',')


class CatalogPagination(LimitOffsetPagination):
    """products-list-v2 R15: 24 por defecto, como mucho 100; con `include=series`, como mucho 24 (home-precios R5)."""
    default_limit = 24
    max_limit = 100

    def get_limit(self, request):
        limit = super().get_limit(request)
        if limit is not None and wants_series(request):
            return min(limit, SERIES_MAX_LIMIT)
        return limit


class ProductListView(PublicCatalogMixin, ListAPIView):
    """
    Catálogo v2 (spec products-list-v2): filtros por slug, precio, stock, descuento, búsqueda y `exclude`; orden por
    precio, nombre, descuento, mayor baja y recientes. Solo productos vigentes salvo `include_stale=true`.
    """
    serializer_class = SerializerProductV2
    pagination_class = CatalogPagination
    filter_backends = [DjangoFilterBackend, CatalogOrderingFilter]
    filterset_class = CatalogFilter

    def get_queryset(self):
        return catalog_queryset()

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        context = self.get_serializer_context()
        if wants_series(request):
            # home-precios R4, E9: una sola consulta para las series de toda la página.
            context['series'] = price_series([product.code for product in page])
        serializer = self.get_serializer_class()(page, many=True, context=context)
        return self.get_paginated_response(serializer.data)


class ProductDiscountListView(PublicCatalogMixin, ListAPIView):
    """
    Devuelve los productos que tienen algún tipo de descuento
    discount_status: True
    """
    serializer_class = SerializerProduct
    pagination_class = LimitOffsetPagination

    def get_queryset(self):
        queryset = Product.objects.all()  # Por defecto, traer todos los productos
        discount_status = self.request.query_params.get('discount_status')  # Obtener el parámetro de la URL
        if discount_status is not None:
            if discount_status.lower() in ['true', '1']:  # Convertir string a booleano
                queryset = queryset.filter(discount_status=True)
            elif discount_status.lower() in ['false', '0']:
                queryset = queryset.filter(discount_status=False)

        return queryset


class ProductNameListView(PublicCatalogMixin, ListAPIView):
    """
    Api para consulta parciales, busca texto contenido en la columna
    """
    queryset = Product.objects.all()
    serializer_class = SerializerProduct
    pagination_class = LimitOffsetPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductNameFilter


class PriceListView(PublicCatalogMixin, APIView):
    """
    Historial de precios de un producto, un punto por día de Lima (spec estadisticas-precio R10, R11).

    `?code=<code>&desde=AAAA-MM-DD&hasta=AAAA-MM-DD` (fechas opcionales, inclusivas). Sin paginar.
    400 sin `code` o con fechas inválidas; 404 si el producto no existe; `[]` si no hay precios en el rango.
    """

    def get(self, request):
        params = SerializerPriceRange(data=request.query_params)
        params.is_valid(raise_exception=True)
        code = params.validated_data['code']
        if not Product.objects.filter(code=code).exists():
            raise NotFound(detail="Product not found.")

        queryset = Price.objects.filter(code_id=code, datetime_scraper__isnull=False)
        # Filtro por instantes (usa el índice code + datetime_scraper); el día se calcula en hora de Lima (R1).
        if desde := params.validated_data.get('desde'):
            queryset = queryset.filter(datetime_scraper__gte=datetime.combine(desde, time.min, LIMA))
        if hasta := params.validated_data.get('hasta'):
            queryset = queryset.filter(
                datetime_scraper__lt=datetime.combine(hasta + timedelta(days=1), time.min, LIMA))
        # R2: un precio por día, la última fila del día.
        daily = (
            queryset.annotate(date=TruncDate('datetime_scraper', tzinfo=LIMA))
            .order_by('date', '-datetime_scraper')
            .distinct('date')
            .values('date', 'price_pen', 'price_usd', 'price_usd_source', 'fx_rate', 'discount')
        )
        return Response(SerializerDailyPrice(daily, many=True).data)


class StockListView(PublicCatalogMixin, ListAPIView):
    """
    Api para consulta del stock historico de un producto unico
    """
    queryset = Stock.objects.all()
    serializer_class = SerializerStocks
    pagination_class = LimitOffsetPagination

    def get_queryset(self):
        code = self.request.query_params.get('code', None)
        if not code:
            raise NotFound(detail="The 'code' parameter is required.")

        # Filtra por la clave foránea code_id de la tabla Stock (BE-005: antes consultaba Price)
        queryset = Stock.objects.filter(code_id=code).order_by("datetime_scraper")

        if not queryset.exists():
            raise NotFound(detail="No stock found for the provided 'code'.")

        return queryset


class ProductDetailView(PublicCatalogMixin, RetrieveAPIView):
    """
    Api para consulta de datos actuales asociado a un solo producto (no historico).
    """
    serializer_class = SerializerProductDetail
    lookup_field = 'code'

    def get_queryset(self):
        # Responde también para productos no vigentes (products-list-v2, E13).
        return catalog_queryset()

    def get_serializer_context(self):
        context = super().get_serializer_context()
        product = getattr(self, '_product', None)
        if product is not None:
            # producto-agrupado R10: todas las ofertas del grupo (incluida la propia), o solo la propia.
            if product.group_id:
                context['offers'] = list(
                    catalog_queryset().filter(group_id=product.group_id).order_by(*offer_ordering()))
            else:
                context['offers'] = [product]
        return context

    def get_object(self):
        self._product = super().get_object()
        return self._product


class TaxonomyListView(PublicCatalogMixin, ListAPIView):
    """
    Base de company-list, brand-list y category-list (spec catalogo-acceso-y-taxonomia R7, R8).

    Lista simple sin paginar: `id`, `name`, `slug`, `product_count`. `product_count` cuenta solo los productos
    vigentes, como `products-list` (BE-075), con o sin stock (D4), en la misma consulta. Orden por `name`/`product_count` (± ), por defecto `name`.
    """
    model = None
    filter_backends = [OrderingFilter]
    ordering_fields = ['name', 'product_count']
    ordering = ['name']

    def get_queryset(self):
        # related_name de las FK de Product hacia Company/Brand/Category es 'Product'
        current = with_is_current(Product.objects.all()).filter(is_current=True).values('pk')
        return self.model.objects.annotate(product_count=Count('Product', filter=Q(Product__in=current)))


class ProductCompany(TaxonomyListView):
    """
    Api para consultar la lista de tiendas
    """
    model = Company
    serializer_class = SerializerCompany


class ProductBrand(TaxonomyListView):
    """
    Api para consultar la lista de marcas
    """
    model = Brand
    serializer_class = SerializerBrand


class ProductCategory(TaxonomyListView):
    """
    Api para consultar la lista de categorias
    """
    model = Category
    serializer_class = SerializerCategory


class ScrapeStatusView(PublicCatalogMixin, APIView):
    """
    Fecha y hora del fin del pipeline (B-53; spec carga-scraper §3.2, ADR 0014).

    `finished_at` = el de la última corrida `ok` o `partial` ya cerrada (`products_scraperun`), ISO 8601 en UTC.
    Respaldo de transición: mientras la tabla no tenga ninguna corrida (carga del Airflow viejo), el
    `datetime_scraper` más reciente de `products_price`. Si ya hay corridas pero ninguna cerrada, `null`.
    """

    def get(self, request):
        latest = (ScrapeRun.objects.filter(status__in=CLOSABLE_STATUSES, finished_at__isnull=False)
                  .aggregate(latest=Max('finished_at'))['latest'])
        if latest is None and not ScrapeRun.objects.exists():
            latest = Price.objects.aggregate(latest=Max('datetime_scraper'))['latest']
        finished_at = DateTimeField().to_representation(latest) if latest else None
        return Response({'finished_at': finished_at})


class ScrapeRunCloseView(APIView):
    """
    `POST internal/scrape-runs/<id>/close/` (carga-scraper D2): cierra el pipeline de una corrida. Solo red interna.

    Autenticado con el header `x-pipeline-secret` (`settings.PIPELINE_SECRET`, comparación en tiempo constante); sin
    secreto configurado responde 403 siempre. Sin throttling: el scraper lo llama una vez por corrida. Síncrono:
    responde al terminar (el timeout de gunicorn está en `config/gunicorn/conf.py`).
    """
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request, run_id):
        expected = settings.PIPELINE_SECRET
        received = request.headers.get('x-pipeline-secret', '')
        if not expected or not hmac.compare_digest(received.encode(), expected.encode()):
            return Response({'detail': 'Forbidden.'}, status=403)
        try:
            run = close_run(run_id)
        except RunNotFound:
            raise NotFound(detail='Scrape run not found.')
        except RunInProgress:
            return Response({'detail': 'Ya se está cerrando una corrida.'}, status=409)
        except RunNotClosable as error:
            return Response({'detail': str(error)}, status=409)
        except Exception:  # B5: finished_at queda nulo; el detalle va solo al log, el scraper no revalida
            logger.exception('Cierre de la corrida %s falló', run_id)
            return Response({'detail': 'Pipeline failed'}, status=500)
        return Response({'id': run.pk, 'finished_at': DateTimeField().to_representation(run.finished_at)})


class OfferDetailView(PublicCatalogMixin, RetrieveAPIView):
    """
    `GET offers/<code>/`: URL de la tienda para `/ir/[offerId]` (spec producto-agrupado, B-51).
    404 si la oferta no existe o no tiene `link` (B1, B2, D8).
    """
    serializer_class = SerializerOfferLink
    lookup_field = 'code'

    def get_queryset(self):
        return Product.objects.select_related('company').filter(link__isnull=False).exclude(link='')


class OfferClickView(PublicCatalogMixin, APIView):
    """
    `POST offers/<code>/click/`: cuenta una salida a la tienda (R14, B-52). Sin body, responde 204.
    No guarda IP, user-agent ni cookies. Excepción aprobada a "catálogo solo GET" (D10).
    """

    def post(self, request, code):
        product = Product.objects.filter(code=code).only('code', 'company_id').first()
        if product is None:
            raise NotFound(detail="Offer not found.")
        OfferClick.objects.create(offer=product, company_id=product.company_id)
        return Response(status=204)
