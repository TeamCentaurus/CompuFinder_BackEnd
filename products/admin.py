from django.contrib import admin
from rest_framework_api_key.admin import APIKeyModelAdmin
from rest_framework_api_key.models import APIKey

from .models import ApiKey, Brand, Category, Company, MatchDecision, OfferClick, Price, Product, ProductGroup, Stock

admin.site.register(Company)
admin.site.register(Brand)
admin.site.register(Category)
admin.site.register(Stock)
admin.site.register(Price)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """
    Corrección manual del agrupado (spec producto-agrupado R8): cambiar `group` a mano fija el producto
    (`group_locked = true`, `group_source = 'manual'`) y el scraper deja de moverlo. "Liberar" lo devuelve al scraper
    (`homologar` reevalúa toda oferta no fijada) y borra `group_source` (homologacion-productos R12).
    """
    list_display = ('code', 'name', 'company', 'brand', 'price_pen', 'group', 'group_locked', 'group_source')
    list_filter = ('company', 'group_locked', 'group_source', 'category')
    search_fields = ('code', 'name', 'mpn')
    raw_id_fields = ('group',)
    actions = ['separar_y_fijar', 'liberar']

    def save_model(self, request, obj, form, change):
        if 'group' in form.changed_data:
            obj.group_locked = True
            obj.group_source = 'manual'  # homologacion-productos D2
        super().save_model(request, obj, form, change)

    @admin.action(description='Separar de su grupo y fijar (el scraper no lo vuelve a agrupar)')
    def separar_y_fijar(self, request, queryset):
        queryset.update(group=None, group_locked=True, group_source='manual')

    @admin.action(description='Liberar (el scraper vuelve a decidir su grupo)')
    def liberar(self, request, queryset):
        queryset.update(group_locked=False, group_source=None)


class ProductInline(admin.TabularInline):
    model = Product
    fields = ('code', 'name', 'company', 'price_pen', 'group_locked')
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ProductGroup)
class ProductGroupAdmin(admin.ModelAdmin):
    """Grupos: los automáticos tienen `mpn`; para unir a mano, crear un grupo sin `mpn` y asignarlo en cada producto."""
    list_display = ('id', 'name', 'mpn', 'brand', 'category', 'created_at')
    search_fields = ('name', 'mpn')
    list_filter = ('category',)
    inlines = [ProductInline]


@admin.register(OfferClick)
class OfferClickAdmin(admin.ModelAdmin):
    list_display = ('offer', 'company', 'clicked_at')
    list_filter = ('company',)
    raw_id_fields = ('offer',)


@admin.register(MatchDecision)
class MatchDecisionAdmin(admin.ModelAdmin):
    """Caché de decisiones del LLM (homologacion-productos D3): solo lectura; la escribe el scraper."""
    list_display = ('offer', 'candidate', 'match', 'confidence', 'model', 'decided_at')
    list_filter = ('match', 'model')
    search_fields = ('offer__code', 'candidate__code', 'reason')
    raw_id_fields = ('offer', 'candidate')


# api-keys D1: la tabla propia de la librería no se usa; se administra `products.ApiKey` (con `tier`).
admin.site.unregister(APIKey)


@admin.register(ApiKey)
class ApiKeyAdmin(APIKeyModelAdmin):
    """Alta (la clave se muestra una vez) y revocación (`revoked`) de API keys; spec api-keys R5."""
    list_display = ('prefix', 'name', 'tier', 'created', 'last_used_at', 'expiry_date', '_has_expired', 'revoked')
    list_filter = ('tier', 'revoked', 'created')

    def get_readonly_fields(self, request, obj=None):
        return super().get_readonly_fields(request, obj) + ('last_used_at',)
