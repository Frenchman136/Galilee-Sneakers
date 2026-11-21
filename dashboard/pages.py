"""Staff pages that are not plain model forms: the shop till, receipts, receiving stock."""
import json
from datetime import datetime, time

from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.files.storage import default_storage
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import Product, ProductPrice, Variant
from core import branding
from core.models import Country, SiteSettings
from orders.models import Order
from orders.services import Line, OrderError, record_walk_in_sale, void_walk_in_sale

from .analytics import can_see_profit

SALE_PAYMENTS = [("cash", "Cash"), ("mtn_momo", "MTN MoMo"), ("airtel_money", "Airtel Money"), ("mpesa", "M-Pesa"), ("card", "Card")]


def _thumb(product):
    image = product.primary_image
    return default_storage.url(f"{image.base_path}-200w.webp") if image else ""


def _page(request, template, title, **extra):
    ctx = {**admin.site.each_context(request), "title": title, **extra}
    return TemplateResponse(request, template, ctx)


def _need(request, perm):
    if not request.user.has_perm(perm):
        raise Http404()


# ------------------------------------------------------------------------------------------- the till
@staff_member_required
def sell(request):
    _need(request, "orders.view_order")
    show_cost = can_see_profit(request.user)
    countries = list(Country.objects.filter(is_active=True).order_by("position", "name"))
    prices = {}
    for pp in ProductPrice.objects.filter(country__in=countries):
        prices.setdefault(pp.product_id, {})[pp.country.code] = {"price": pp.current, **({"cost": pp.cost} if show_cost else {})}
    products = []
    qs = (Product.objects.filter(status=Product.PUBLISHED, variants__is_active=True, variants__stock__gt=0)
          .distinct().prefetch_related("variants", "images").order_by("name"))
    for p in qs:
        sizes = [{"id": v.pk, "label": v.size_label + (f" · {v.color}" if v.color else ""), "stock": v.stock}
                 for v in p.variants.all() if v.is_active and v.stock > 0]
        if sizes and p.pk in prices:
            products.append({"id": p.pk, "name": p.name, "photo": _thumb(p), "sizes": sizes, "prices": prices[p.pk]})
    recent = (Order.objects.filter(source=Order.WALK_IN).exclude(status=Order.CANCELLED)
              .select_related("country").prefetch_related("items")[:8])
    return _page(request, "admin/sell.html", "Sell in shop", products=products, show_cost=show_cost,
                 countries=[{"code": c.code, "name": c.name, "currency": c.currency_code} for c in countries],
                 payments=SALE_PAYMENTS, recent=recent, today=timezone.localdate().isoformat())


@staff_member_required
@require_POST
def sell_submit(request):
    _need(request, "orders.view_order")
    try:
        data = json.loads(request.body)
        country = Country.objects.get(code=data["country"], is_active=True)
        lines, prices = [], {}
        for row in data["items"]:
            variant = Variant.objects.get(pk=int(row["variant"]))
            qty, price = int(row["qty"]), int(row["price"])
            if qty < 1 or price < 0:
                raise OrderError("Check the quantity and price.")
            lines.append(Line(variant, qty))
            prices[variant.pk] = price
        sold_at = None
        if data.get("date"):
            day = datetime.strptime(data["date"], "%Y-%m-%d").date()
            if day > timezone.localdate():
                raise OrderError("A sale can't be in the future.")
            if day < timezone.localdate():
                sold_at = timezone.make_aware(datetime.combine(day, time(12, 0)))
        method = data.get("payment_method", "cash")
        if method not in dict(SALE_PAYMENTS):
            raise OrderError("Choose how the customer paid.")
        order = record_walk_in_sale(country=country, lines=lines, payment_method=method, user=request.user,
                                    customer_name=(data.get("customer_name") or "").strip()[:100],
                                    phone=(data.get("phone") or "").strip()[:20], prices=prices, sold_at=sold_at)
    except OrderError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except (KeyError, ValueError, TypeError, Variant.DoesNotExist, Country.DoesNotExist):
        return JsonResponse({"error": "Something is missing. Please check the sale and try again."}, status=400)
    return JsonResponse({"ok": True, "reference": order.reference, "total": f"{order.currency} {order.total:,}",
                         "receipt": reverse("dashboard:receipt", args=[order.pk])})


@staff_member_required
@require_POST
def void_sale(request, pk):
    _need(request, "orders.view_order")
    order = get_object_or_404(Order, pk=pk)
    try:
        void_walk_in_sale(order, user=request.user)
        messages.success(request, f"Sale {order.reference} undone. The pairs are back in stock.")
    except OrderError as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:sell")


@staff_member_required
def receipt(request, pk):
    _need(request, "orders.view_order")
    order = get_object_or_404(Order.objects.select_related("country").prefetch_related("items"), pk=pk)
    return render(request, "admin/receipt.html", {
        "order": order, "site": SiteSettings.load(), "logo": branding.logo_url(), "stamp": branding.stamp_url(),
        "show_cost": False,
    })


# ------------------------------------------------------------------------------------ receive stock
SIZES = {
    "EU": [str(n) for n in range(36, 48)],
    "UK": [str(n) for n in range(3, 13)],
    "US": [str(n) for n in range(4, 14)],
    "LETTER": ["XS", "S", "M", "L", "XL", "XXL"],
    "ONE": ["ONE"],
}


@staff_member_required
def receive(request):
    _need(request, "inventory.add_stockmovement")
    show_cost = can_see_profit(request.user)
    countries = [{"code": c.code, "name": c.name, "currency": c.currency_code}
                 for c in Country.objects.filter(is_active=True).order_by("position", "name")]
    products = []
    for p in Product.objects.exclude(status=Product.ARCHIVED).prefetch_related("variants", "prices__country").order_by("name"):
        products.append({
            "id": p.pk, "name": p.name, "photo": _thumb(p), "system": p.size_system, "sizes": SIZES.get(p.size_system, SIZES["EU"]),
            "variants": [{"size": v.size, "color": v.color, "stock": v.stock} for v in p.variants.all()],
            "costs": {pp.country.code: pp.cost for pp in p.prices.all()} if show_cost else {},
            "has_price": {pp.country.code: True for pp in p.prices.all()},
        })
    return _page(request, "admin/receive.html", "Receive stock", products=products, countries=countries, show_cost=show_cost,
                 add_url=reverse("admin:catalog_product_add"))


@staff_member_required
@require_POST
def receive_submit(request):
    from inventory.models import StockMovement
    from inventory.services import change_stock

    _need(request, "inventory.add_stockmovement")
    try:
        data = json.loads(request.body)
        product = Product.objects.get(pk=int(data["product"]))
        country = Country.objects.get(code=data["country"])
        color = (data.get("color") or "").strip()[:40]
        rows = [(str(r["size"]).strip()[:10], int(r["qty"])) for r in data["rows"] if int(r["qty"]) > 0]
        if not rows:
            raise OrderError("Type how many pairs arrived in at least one size.")
        if any(q > 5000 for _, q in rows):
            raise OrderError("That quantity looks too big. Please check.")
        paid = data.get("cost")
        paid = int(paid) if paid not in (None, "") else None
        if paid is not None and paid < 0:
            raise OrderError("The cost can't be negative.")
    except OrderError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except (KeyError, ValueError, TypeError, Product.DoesNotExist, Country.DoesNotExist):
        return JsonResponse({"error": "Something is missing. Please check and try again."}, status=400)

    from django.db import transaction
    from django.db.models import Sum

    total_new = sum(q for _, q in rows)
    note = (data.get("note") or "").strip()[:150]
    with transaction.atomic():
        before = Variant.objects.filter(product=product).aggregate(s=Sum("stock"))["s"] or 0
        for size, qty in rows:
            variant = Variant.objects.filter(product=product, size=size, color=color).first()
            if variant is None and not color:
                same_size = list(Variant.objects.filter(product=product, size=size)[:2])
                if len(same_size) == 1:  # no colour typed and only one colour exists for this size: it is that one
                    variant = same_size[0]
            if variant is None:
                variant = Variant.objects.create(product=product, size=size, color=color, size_system=product.size_system)
            if not variant.is_active:
                variant.is_active = True
                variant.save(update_fields=["is_active"])
            label = f"Received {qty}" + (f" at {country.currency_code} {paid:,} each" if paid is not None else "")
            change_stock(variant, qty, StockMovement.RESTOCK, user=request.user, note=(label + (f" - {note}" if note else "")))
        cost_msg = ""
        if paid is not None and can_see_profit(request.user):
            pp = ProductPrice.objects.filter(product=product, country=country).first()
            if pp:
                old = pp.cost
                pp.cost = round((before * old + total_new * paid) / (before + total_new)) if old and before else paid
                pp.save(update_fields=["cost"])
                cost_msg = f" Average cost is now {country.currency_code} {pp.cost:,} per pair."
            else:
                cost_msg = f" This shoe has no {country.name} price yet, so the cost was not saved. Set the price on the product page."
    return JsonResponse({"ok": True, "message": f"Added {total_new} pair{'s' if total_new != 1 else ''} of {product.name}.{cost_msg}"})
