from django import forms
from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.decorators import action

from catalog.models import Variant
from core.models import Country

from .models import Delivery, Order, OrderItem, OrderStatusEvent, Payment
from .services import Line, OrderError, record_walk_in_sale, set_order_status

STATUS_COLORS = {
    "pending": "#b25e00", "confirmed": "#0071e3", "paid": "#0071e3", "packed": "#5e5ce6",
    "out_for_delivery": "#5e5ce6", "delivered": "#1d8a3c", "cancelled": "#8e8e93",
}


class ItemInline(TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    fields = ("product_name", "size", "color", "quantity", "unit_price")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class EventInline(TabularInline):
    model = OrderStatusEvent
    extra = 0
    can_delete = False
    fields = ("created_at", "status", "note", "created_by")
    readonly_fields = fields
    verbose_name_plural = "Timeline (what the customer sees)"

    def has_add_permission(self, request, obj=None):
        return False


class PaymentInline(TabularInline):
    model = Payment
    extra = 0
    can_delete = False
    fields = ("created_at", "provider", "method", "reference", "amount", "status")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class DeliveryInline(StackedInline):
    model = Delivery
    extra = 0
    can_delete = False
    fields = ("method", "rider_name", "rider_phone", "courier_name", "courier_tracking_number",
              "courier_tracking_url", "estimated_delivery_date")


class OrderForm(forms.ModelForm):
    new_status = forms.ChoiceField(required=False, label="Move order to", choices=[], widget=UnfoldAdminSelectWidget)
    note_to_customer = forms.CharField(required=False, max_length=200, label="Note for the customer (optional)",
                                       help_text="Shown on their tracking page.", widget=UnfoldAdminTextInputWidget)

    class Meta:
        model = Order
        fields = ("needs_review",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("", "- no change -")]
        if self.instance.pk:
            labels = dict(Order.STATUS_CHOICES)
            choices += [(s, labels[s]) for s in self.instance.allowed_next_statuses()]
        self.fields["new_status"].choices = choices


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    form = OrderForm

    class Media:
        js = ("admin/confirm.js",)

    list_display = ("reference", "created_at", "customer_name", "country", "total_display", "payment_status", "status_pill", "attention")
    list_filter = ("status", "payment_status", "country", "source", "needs_review")
    search_fields = ("reference", "customer_name", "phone", "email")
    date_hierarchy = "created_at"
    inlines = [ItemInline, DeliveryInline, PaymentInline, EventInline]
    list_per_page = 30
    actions_list = ["walk_in_link"]
    actions = ["mark_confirmed", "mark_packed", "mark_out_for_delivery", "mark_delivered", "mark_cancelled"]
    readonly_fields = ("reference", "created_at", "customer_name", "phone", "email", "country", "delivery_zone_name",
                      "delivery_address", "notes", "subtotal", "delivery_fee", "total", "deposit_amount",
                      "payment_method", "payment_status", "status", "source", "review_reason", "tracking_link")
    fieldsets = (
        ("Move this order forward", {"fields": ("status", "new_status", "note_to_customer")}),
        ("Customer", {"fields": ("reference", "created_at", "customer_name", "phone", "email", "country")}),
        ("Delivery", {"fields": ("delivery_zone_name", "delivery_address", "notes", "tracking_link")}),
        ("Money", {"fields": ("subtotal", "delivery_fee", "total", "deposit_amount", "payment_method", "payment_status", "source")}),
        ("Needs attention?", {"fields": ("needs_review", "review_reason")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("country")

    def has_add_permission(self, request):
        return False  # orders come from checkout or the walk-in sale page

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Total", ordering="total")
    def total_display(self, obj):
        return f"{obj.currency} {obj.total:,}"

    @admin.display(description="Status", ordering="status")
    def status_pill(self, obj):
        return format_html('<b style="color:{}">{}</b>', STATUS_COLORS.get(obj.status, "#333"), obj.get_status_display())

    @admin.display(description="", boolean=False)
    def attention(self, obj):
        return format_html('<span title="{}" style="color:#d70015;font-weight:700">Check</span>', obj.review_reason) if obj.needs_review else ""

    @admin.display(description="Customer's tracking page")
    def tracking_link(self, obj):
        from .services import tracking_url
        url = tracking_url(obj)
        return format_html('<a href="{}" target="_blank">{}</a>', url, url)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        new_status = form.cleaned_data.get("new_status")
        if new_status:
            try:
                set_order_status(obj, new_status, user=request.user, note=form.cleaned_data.get("note_to_customer", ""))
                messages.success(request, f"{obj.reference} is now {obj.get_status_display().lower()}.")
            except OrderError as exc:
                messages.error(request, str(exc))

    # --- bulk buttons ----------------------------------------------------------------------------
    def _bulk(self, request, queryset, status):
        ok = 0
        for order in queryset:
            try:
                set_order_status(order, status, user=request.user)
                ok += 1
            except OrderError as exc:
                messages.warning(request, str(exc))
        if ok:
            messages.success(request, f"{ok} order(s) updated.")

    @admin.action(description="Confirm (takes stock off)")
    def mark_confirmed(self, request, queryset):
        self._bulk(request, queryset, Order.CONFIRMED)

    @admin.action(description="Mark packed")
    def mark_packed(self, request, queryset):
        self._bulk(request, queryset, Order.PACKED)

    @admin.action(description="Mark out for delivery")
    def mark_out_for_delivery(self, request, queryset):
        self._bulk(request, queryset, Order.OUT_FOR_DELIVERY)

    @admin.action(description="Mark delivered")
    def mark_delivered(self, request, queryset):
        self._bulk(request, queryset, Order.DELIVERED)

    @admin.action(description="Cancel (puts stock back)")
    def mark_cancelled(self, request, queryset):
        self._bulk(request, queryset, Order.CANCELLED)

    # --- walk-in sales ---------------------------------------------------------------------------
    @action(description="Sell in shop", url_path="walk-in-link")
    def walk_in_link(self, request):
        return HttpResponseRedirect(reverse("dashboard:sell"))
