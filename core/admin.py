from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Country, DeliveryZone, Message, Page, SiteSettings


@admin.register(Country)
class CountryAdmin(ModelAdmin):
    list_display = ("name", "code", "currency_code", "phone_prefix", "payment_methods", "is_active")
    list_editable = ("is_active",)
    fieldsets = (
        (None, {"fields": ("name", "code", "currency_code", "is_active", "position")}),
        ("Customers' phones", {"fields": ("phone_prefix", "mobile_prefixes", "whatsapp_number")}),
        ("Checkout", {"fields": ("payment_methods", "cod_deposit", "free_delivery_threshold", "tax_rate")}),
        ("Dashboard goal", {"fields": ("monthly_target",)}),
    )


@admin.register(DeliveryZone)
class DeliveryZoneAdmin(ModelAdmin):
    list_display = ("name", "country", "method", "fee", "estimated_days", "is_active")
    list_filter = ("country", "method", "is_active")
    list_editable = ("fee", "estimated_days", "is_active")
    search_fields = ("name",)


@admin.register(SiteSettings)
class SiteSettingsAdmin(ModelAdmin):
    fieldsets = (
        ("Shop details", {"fields": ("shop_name", "tagline", "address", "phone", "email")}),
        ("Receipts and reports", {"fields": ("logo", "stamp", "receipt_footer")}),
        ("Social media", {"fields": ("instagram_url", "tiktok_url", "facebook_url")}),
    )

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Page)
class PageAdmin(ModelAdmin):
    list_display = ("title", "slug", "is_published", "updated_at")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(Message)
class MessageAdmin(ModelAdmin):
    list_display = ("created_at", "channel", "to", "template", "status")
    list_filter = ("channel", "status")
    search_fields = ("to", "body")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


from .models import Expense  # noqa: E402


@admin.register(Expense)
class ExpenseAdmin(ModelAdmin):
    list_display = ("date", "category", "country", "amount", "note")
    list_filter = ("country", "category", "date")
    date_hierarchy = "date"
    fields = ("country", "date", "category", "amount", "note")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
