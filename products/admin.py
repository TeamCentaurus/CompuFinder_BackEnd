from django.contrib import admin

from .models import Brand, Category, Company, OfferClick, Price, Product, ProductGroup, Stock

admin.site.register(Company)
admin.site.register(Brand)
admin.site.register(Category)
admin.site.register(Stock)
admin.site.register(Price)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """
    Corrección manual del agrupado (spec producto-agrupado R8): cambiar `group` a mano fija el producto
    (`group_locked = true`) y `agrupar_productos` deja de tocarlo. "Liberar" devuelve el producto al comando.
    """
    list_display = ('code', 'name', 'company', 'brand', 'price_pen', 'group', 'group_locked')
    list_filter = ('company', 'group_locked', 'category')
    search_fields = ('code', 'name')
    raw_id_fields = ('group',)
    actions = ['separar_y_fijar', 'liberar']

    def save_model(self, request, obj, form, change):
        if 'group' in form.changed_data:
            obj.group_locked = True
        super().save_model(request, obj, form, change)

    @admin.action(description='Separar de su grupo y fijar (el comando no lo vuelve a agrupar)')
    def separar_y_fijar(self, request, queryset):
        queryset.update(group=None, group_locked=True)

    @admin.action(description='Liberar (el comando vuelve a decidir su grupo)')
    def liberar(self, request, queryset):
        queryset.update(group_locked=False)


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
    list_display = ('id', 'mpn', 'brand', 'category', 'created_at')
    search_fields = ('mpn',)
    list_filter = ('category',)
    inlines = [ProductInline]


@admin.register(OfferClick)
class OfferClickAdmin(admin.ModelAdmin):
    list_display = ('offer', 'company', 'clicked_at')
    list_filter = ('company',)
    raw_id_fields = ('offer',)
