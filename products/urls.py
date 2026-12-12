from django.urls import path
from .views import (
    PriceListView,
    ProductBrand,
    ProductCategory,
    ProductCompany,
    ProductDetailView,
    ProductDiscountListView,
    ProductListView,
    OfferClickView,
    OfferDetailView,
    ProductNameListView,
    ScrapeStatusView,
    StockListView,
)

urlpatterns = [
    path('products-list/', ProductListView.as_view(), name='product-list'),
    path('products-discount/', ProductDiscountListView.as_view(), name='product-discount'),
    path('product-detail/<str:code>', ProductDetailView.as_view(), name='product-detail'),
    path('product-name/', ProductNameListView.as_view(), name='product-name'),
    path('prices/', PriceListView.as_view(), name='price-list'),
    path('stock/', StockListView.as_view(), name='stock-list'),
    path('company-list/', ProductCompany.as_view(), name='company-list'),
    path('brand-list/', ProductBrand.as_view(), name='brand-list'),
    path('category-list/', ProductCategory.as_view(), name='category-list'),
    path('scrape-status/', ScrapeStatusView.as_view(), name='scrape-status'),
    path('offers/<str:code>/', OfferDetailView.as_view(), name='offer-detail'),
    path('offers/<str:code>/click/', OfferClickView.as_view(), name='offer-click'),
]




# Catalogo v2 (specs/products-list-v2.md, specs/estadisticas-precio.md): solo productos vigentes, 24 por pagina (max 100)
# /api/v1/products/products-list/?category=tarjeta-de-video&brand=asus,msi&company=impacto
# /api/v1/products/products-list/?price_pen__gte=1000&price_pen__lte=3000&in_stock=true&has_discount=true
# /api/v1/products/products-list/?search=rtx 4070 asus            (sin ordering: por relevancia)
# /api/v1/products/products-list/?ordering=-price_drop             (price_pen, -price_pen, name, -name, -discount, -price_drop, -created_at)
# /api/v1/products/products-list/?category=monitores&exclude=019485001&limit=4
# /api/v1/products/products-list/?include_stale=true              (incluye productos que la tienda ya no publica)

# Detalle (misma forma que un item de la lista, tambien para no vigentes)
# /api/v1/products/product-detail/019116001

# Obsoletos (forma vieja, se quitan cuando el front use search y has_discount)
# /api/v1/products/products-discount/?discount_status=true
# /api/v1/products/product-name/?name=texto

# Ofertas (producto-agrupado): URL de la tienda y conteo de clics (POST sin body -> 204)
# /api/v1/products/offers/019116001/
# /api/v1/products/offers/019116001/click/

# Historial de precios: un punto por dia de Lima, sin paginar
# /api/v1/products/prices/?code=019116001&desde=2024-11-01&hasta=2025-01-20

# Consulta de endpoint de tablas maestras
# /api/v1/products/company-list/?ordering=name        lista de empresas orden A-Z, para orden Z-A usar (?ordering=-name)
# /api/v1/products/brand-list/?ordering=name          lista de marcas orden A-Z, para orden Z-A usar (?ordering=-name)
# /api/v1/products/category-list/?ordering=name       lista de categorias de productos orden A-Z, para orden Z-A usar (?ordering=-name)
# Las tres listas devuelven id, name, slug, product_count y aceptan ordering=product_count / -product_count

# Fecha del ultimo scrape
# /api/v1/products/scrape-status/                     {"finished_at": "2026-12-10T23:41:12Z"} o null