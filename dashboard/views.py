"""The owner's home screen in the admin, plus CSV downloads. Money is reported per currency, never added across countries."""
import csv
from datetime import timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.utils import timezone

from core.models import Country
from orders.models import Order, OrderItem

from .analytics import build_report, can_see_profit

COUNTED = [Order.CONFIRMED, Order.PAID, Order.PACKED, Order.OUT_FOR_DELIVERY, Order.DELIVERED]


def dashboard_callback(request, context):
    from django.urls import reverse

    from .analytics import activity, attention, checklist, greeting, headline, month_goal

    context["hello"] = greeting(request.user)
    context["attention"] = attention(request.user)
    context["feed"] = activity()
    context["setup_steps"] = [(label, done, reverse(url)) for label, done, url in checklist()]
    context["can_sell"] = request.user.has_perm("orders.view_order")
    context["can_receive"] = request.user.has_perm("inventory.add_stockmovement")
    context["can_add_shoes"] = request.user.has_perm("catalog.add_product")
    context["can_expense"] = request.user.has_perm("core.add_expense")
    if can_see_profit(request.user):
        countries = list(Country.objects.filter(is_active=True).order_by("position", "name"))
        code = request.GET.get("c", "").upper()
        country = next((c for c in countries if c.code == code), countries[0] if countries else None)
        try:
            days = int(request.GET.get("days", 1))
        except ValueError:
            days = 1
        days = days if days in (1, 7, 30, 365) else 1
        if country:
            report = build_report(country, days)
            context.update({
                "show_profit": True, "report": report, "countries": countries, "period_days": days,
                "periods": [(1, "Today"), (7, "Week"), (30, "Month"), (365, "Year")],
                "headline": headline(report, days), "goal": month_goal(country), "country": country,
            })
    return context


def _csv(filename, header, rows):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


@staff_member_required
def export_orders(request):
    rows = [
        (o.reference, o.created_at.strftime("%Y-%m-%d %H:%M"), o.country.code, o.customer_name, o.phone, o.currency,
         o.subtotal, o.delivery_fee, o.total, o.payment_method, o.payment_status, o.status, o.source)
        for o in Order.objects.select_related("country")
    ]
    return _csv("orders.csv", ["reference", "date", "country", "customer", "phone", "currency", "subtotal",
                               "delivery", "total", "payment", "payment_status", "status", "source"], rows)


@staff_member_required
def export_stock(request):
    from catalog.models import Variant

    rows = [(v.product.name, v.sku, v.size_label, v.color, v.stock, v.get_size_system_display())
            for v in Variant.objects.select_related("product").order_by("product__name", "size")]
    return _csv("stock.csv", ["product", "sku", "size", "colour", "in_stock", "size_system"], rows)
