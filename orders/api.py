"""Bag and tracking JSON used by the site's JavaScript (and a future app)."""
import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods

from core.countries import get_active_countries, guess_country

from . import cart as cart_service
from .models import Order


def _country(request):
    code = (request.GET.get("country") or "").lower()
    return get_active_countries().get(code) or guess_country(request)


def _body(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _payload(request, country):
    return cart_service.cart_payload(cart_service.get_cart(request, create=False), country)


@require_GET
def cart_get(request):
    return JsonResponse(_payload(request, _country(request)))


@require_http_methods(["POST"])
def cart_add(request):
    from catalog.models import Variant

    country, data = _country(request), _body(request)
    try:
        variant = Variant.objects.select_related("product").get(pk=int(data.get("variant_id")))
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError, Variant.DoesNotExist):
        return JsonResponse({"error": "Please choose a size."}, status=400)
    cart = cart_service.get_cart(request)
    try:
        cart_service.add_item(cart, variant, quantity, country)
    except cart_service.CartError as exc:
        return JsonResponse({"error": str(exc), **_payload(request, country)}, status=400)
    return JsonResponse(_payload(request, country), status=201)


@require_http_methods(["PATCH", "DELETE"])
def cart_item(request, item_id):
    country = _country(request)
    cart = cart_service.get_cart(request, create=False)
    if cart is None:
        return JsonResponse(_payload(request, country))
    if request.method == "DELETE":
        cart_service.remove_item(cart, item_id)
    else:
        try:
            cart_service.set_quantity(cart, item_id, int(_body(request).get("quantity", 1)))
        except (TypeError, ValueError):
            return JsonResponse({"error": "Invalid quantity."}, status=400)
        except cart_service.CartError as exc:
            return JsonResponse({"error": str(exc), **_payload(request, country)}, status=400)
    return JsonResponse(_payload(request, country))


@require_GET
def order_status(request, token):
    """Safe for customers: the secret token is the key. No phone number or address is returned."""
    order = get_object_or_404(Order.objects.select_related("country", "delivery").prefetch_related("events", "items"),
                              tracking_token=token)
    delivery = order.delivery
    return JsonResponse({
        "reference": order.reference,
        "status": order.status,
        "status_label": order.get_status_display(),
        "payment_status": order.payment_status,
        "currency": order.currency,
        "total": order.total,
        "balance_on_delivery": order.balance_on_delivery,
        "delivery_method": delivery.method,
        "rider_name": delivery.rider_name,
        "courier_name": delivery.courier_name,
        "courier_tracking_number": delivery.courier_tracking_number,
        "courier_tracking_url": delivery.courier_tracking_url,
        "steps": [{"key": s["key"], "label": s["label"], "state": s["state"],
                   "at": s["at"].isoformat() if s["at"] else None, "note": s["note"]} for s in order.timeline()],
        "items": [{"name": i.product_name, "size": i.size, "quantity": i.quantity, "unit_price": i.unit_price}
                  for i in order.items.all()],
    })
