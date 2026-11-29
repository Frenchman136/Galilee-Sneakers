import time

from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.models import DeliveryZone
from payments.providers import mock_allowed, online_payments_available
from payments.services import start_payment

from . import cart as cart_service
from .forms import CheckoutForm
from .models import Order
from .services import Line, OrderError, create_order


def cart_page(request, country):
    return render(request, "pages/cart.html", {"cart": cart_service.cart_payload(cart_service.get_cart(request, create=False), country)})


def _zones_json(country):
    return [
        {"id": z.pk, "name": z.name, "fee": z.fee, "method": z.method, "estimate": z.estimated_days}
        for z in DeliveryZone.objects.filter(country=country, is_active=True)
    ]


def checkout(request, country):
    cart = cart_service.get_cart(request, create=False)
    payload = cart_service.cart_payload(cart, country)
    if not payload["items"]:
        return redirect(reverse("orders:cart", args=[country.code_lower]))
    error = ""
    if request.method == "POST":
        form = CheckoutForm(request.POST, country=country)
        if not payload["all_ok"]:
            error = "Some items in your bag need attention. Please review them first."
        elif form.is_valid():
            data = form.cleaned_data
            lines = [Line(v, q) for v, q in cart_service.cart_lines(cart)]
            try:
                order = create_order(
                    country=country, lines=lines, customer_name=data["customer_name"], phone=data["phone"],
                    email=data["email"], zone=data["delivery_zone"], address=data["delivery_address"],
                    notes=data["notes"], payment_method=data["payment_method"],
                    user=request.user if request.user.is_authenticated else None,
                )
            except OrderError as exc:
                error = str(exc)
            else:
                cart_service.clear(cart)
                if order.amount_due_now > 0:
                    start_payment(order, data.get("mobile_money_phone") or order.phone)
                    return redirect(reverse("orders:pay", args=[country.code_lower, order.tracking_token]))
                return redirect(reverse("orders:thanks", args=[country.code_lower, order.tracking_token]))
    else:
        form = CheckoutForm(country=country)
    ctx = {"cart": payload, "form": form, "error": error, "zones_json": _zones_json(country),
                      # Only promise a deposit when it can really be collected (a payment provider is connected).
           "deposit": country.cod_deposit if online_payments_available() else 0}
    return render(request, "pages/checkout.html", ctx)


def _order_or_404(token):
    return get_object_or_404(Order.objects.select_related("country", "delivery"), tracking_token=token)


def pay(request, country, token):
    order = _order_or_404(token)
    if order.payment_status in (Order.PAYMENT_PAID, Order.PARTIAL):
        return redirect(reverse("orders:thanks", args=[country.code_lower, token]))
    payment = order.payments.first()
    return render(request, "pages/pay.html", {"order": order, "payment": payment, "mock": mock_allowed()})


def thanks(request, country, token):
    order = _order_or_404(token)
    return render(request, "pages/thanks.html", {"order": order, "items": order.items.all()})


# ---------------------------------------------------------------------------------- tracking
def _rate_limited(request):
    ip = request.META.get("REMOTE_ADDR", "?")
    key = f"track_{ip}_{int(time.time() // 60)}"
    count = cache.get(key, 0) + 1
    cache.set(key, count, 90)
    return count > 15


def track_lookup(request):
    """Find an order by reference + phone. Wrong answers all look the same, so nobody can probe for orders."""
    error = ""
    if request.method == "POST":
        if _rate_limited(request):
            error = "Too many tries. Please wait a minute and try again."
        else:
            ref = (request.POST.get("reference") or "").strip().upper()
            phone = request.POST.get("phone") or ""
            order = Order.objects.select_related("country").filter(reference=ref).first()
            if order and order.country.normalize_phone(phone) == order.phone:
                return redirect(reverse("tracking:detail", args=[order.tracking_token]))
            error = "We couldn't find an order with those details. Check the reference and the phone number you used."
    return render(request, "pages/track.html", {"error": error, "order": None})


def track_detail(request, token):
    order = get_object_or_404(Order.objects.select_related("country", "delivery").prefetch_related("events", "items"),
                              tracking_token=token)
    request.country = order.country
    return render(request, "pages/track.html", {"order": order, "items": order.items.all(), "steps": order.timeline(), "error": ""})
