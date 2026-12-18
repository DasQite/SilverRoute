from django.contrib import admin
from django.contrib.auth.models import User, Group
from .models import Activity, Rule, Seller, Product

admin.site.site_header = "Серебряный маршрут"
admin.site.site_title = "Центр досуга"
admin.site.index_title = "Управление центром"
# Ограничения и учётные записи участников не редактируются в панели сотрудника.
admin.site.unregister(User)
admin.site.unregister(Group)


class Rules(admin.TabularInline):
    model = Rule
    extra = 0


@admin.register(Activity)
class Activities(admin.ModelAdmin):
    list_display = ("title", "date", "time", "district", "capacity", "booked", "cost")
    search_fields = ("title", "district")
    readonly_fields = ("booked",)
    inlines = [Rules]

    def save_model(self, request, obj, form, change):
        if change:
            old = Activity.objects.select_for_update().get(pk=obj.pk)
            obj.booked = old.booked
        super().save_model(request, obj, form, change)


@admin.register(Rule)
class RulesAdmin(admin.ModelAdmin):
    list_display = ("kind", "activity", "when", "required")
    list_filter = ("required", "when")


@admin.register(Product)
class Products(admin.ModelAdmin):
    list_display = ("code", "title", "kind", "seller", "actual", "stock", "updated")
    list_filter = ("kind", "seller", "stock")
    search_fields = ("code", "title")


admin.site.register(Seller)
