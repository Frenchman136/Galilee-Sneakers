from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import StockAlert, StockMovement


@admin.register(StockMovement)
class StockMovementAdmin(ModelAdmin):
    list_display = ("created_at", "variant", "change", "stock_after", "reason", "order", "created_by")
    list_filter = ("reason",)
    search_fields = ("variant__product__name", "variant__sku")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockAlert)
class StockAlertAdmin(ModelAdmin):
    list_display = ("variant", "contact", "country", "created_at", "notified_at")
    list_filter = ("country",)
    search_fields = ("contact", "variant__product__name")
