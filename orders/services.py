"""Order logic from sections 5 and 13 of the pseudocode: create, confirm, cancel, status changes, walk-in sales.

Rules that matter:
  * Stock is deducted when an order is CONFIRMED (by the admin, or automatically when a payment arrives),
    so unpaid or fake orders never lock up stock.
  * Cancelling a confirmed order puts the stock back.
  * Every status change writes an OrderStatusEvent (the customer's timeline) and sends a message.
"""
import secrets
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from catalog.models import Product, Variant
from catalog.services import price_for
from core import notify
from core.models import DeliveryZone, Message
from inventory.models import StockMovement
from inventory.services import InsufficientStock, change_stock

from .models import Delivery, Order, OrderItem, OrderStatusEvent

REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I to avoid mix-ups when read aloud


class OrderError(Exception):
    """A problem the customer or the admin can understand and fix. The message is safe to show."""


@dataclass
class Line:
    variant: Variant
    quantity: int


def generate_reference():
    while True:
        suffix = "".join(secrets.choice(REF_ALPHABET) for _ in range(5))
        ref = f"{settings.ORDER_PREFIX}-{timezone.localdate():%Y%m%d}-{suffix}"
        if not Order.objects.filter(reference=ref).exists():
            return ref


def tracking_url(order):
    return f"{settings.SITE_URL}{reverse('tracking:detail', args=[order.tracking_token])}"


# --------------------------------------------------------------------------------------- create
@transaction.atomic
def create_order(*, country, lines, customer_name, phone="", payment_method, zone=None, email="",
                 address="", notes="", source=Order.ONLINE, user=None, prices=None):
    """`prices` ({variant id: price}) lets the shop sell below or above the list price (shop sales only)."""
    if not lines:
        raise OrderError("Your bag is empty.")
    if source == Order.ONLINE:
        if payment_method not in country.payment_method_keys:
            raise OrderError(f"That payment method is not available in {country.name}.")
        if zone is None or zone.country_id != country.id or not zone.is_active:
            raise OrderError("Please choose a delivery area.")

    merged = {}
    for line in lines:
        merged[line.variant.pk] = merged.get(line.variant.pk, 0) + line.quantity

    locked = {
        v.pk: v
        for v in Variant.objects.select_for_update(of=("self",))
        .select_related("product__brand", "product__category__parent")
        .filter(pk__in=merged)
    }
    rows = []
    for variant_id, quantity in merged.items():
        variant = locked.get(variant_id)
        if variant is None or not variant.is_active or variant.product.status != Product.PUBLISHED:
            raise OrderError("An item in your bag is no longer available.")
        label = f"{variant.product.name} ({variant.size_label})"
        if quantity < 1:
            raise OrderError("Quantities must be at least 1.")
        if variant.stock == 0:
            raise OrderError(f"{label} has just sold out. Please remove it from your bag.")
        if quantity > variant.stock:
            raise OrderError(f"Only {variant.stock} left of {label}. Please lower the quantity.")
        price_row = price_for(variant.product, country)
        if price_row is None:
            raise OrderError(f"{variant.product.name} is not sold in {country.name}.")
        unit = price_row.current
        if prices and source == Order.WALK_IN and variant.pk in prices:
            unit = prices[variant.pk]
        rows.append((variant, quantity, unit, price_row.cost))

    subtotal = sum(price * qty for _, qty, price, _c in rows)
    fee = 0
    if zone is not None and zone.method != DeliveryZone.PICKUP:
        fee = zone.fee
        if country.free_delivery_threshold and subtotal >= country.free_delivery_threshold:
            fee = 0
    total = subtotal + fee
    deposit = 0
    if source == Order.ONLINE and payment_method == "cash_on_delivery":
        from payments.providers import online_payments_available

        deposit = min(country.cod_deposit, total) if online_payments_available() else 0

    order = Order.objects.create(
        reference=generate_reference(),
        country=country,
        currency=country.currency_code,
        user=user,
        customer_name=customer_name,
        phone=phone,
        email=email,
        delivery_zone=zone,
        delivery_zone_name=zone.name if zone else "",
        delivery_estimate=zone.estimated_days if zone else "",
        delivery_address=address,
        notes=notes,
        subtotal=subtotal,
        delivery_fee=fee,
        total=total,
        deposit_amount=deposit,
        payment_method=payment_method,
        source=source,
    )
    for variant, quantity, price, cost in rows:
        image = variant.product.primary_image
        OrderItem.objects.create(
            order=order,
            variant=variant,
            product_name=variant.product.name,
            brand_name=variant.product.brand.name if variant.product.brand_id else "",
            size=variant.size_label,
            color=variant.color,
            sku=variant.sku,
            unit_price=price,
            unit_cost=cost,
            quantity=quantity,
            image_base=image.base_path if image else "",
        )
    Delivery.objects.create(order=order, method=zone.method if zone else Delivery.PICKUP)
    OrderStatusEvent.objects.create(order=order, status=Order.PENDING, note="Order placed")
    if source == Order.ONLINE:
        transaction.on_commit(lambda: notify_new_order(order.pk))
    return order


# --------------------------------------------------------------------------------------- stock
def _deduct_stock(order, user, reason=StockMovement.ONLINE_SALE):
    for item in order.items.select_related("variant"):
        if item.variant is None:
            raise OrderError(f"{item.product_name} no longer exists, so this order can't be confirmed.")
        try:
            change_stock(item.variant, -item.quantity, reason, order=order, user=user)
        except InsufficientStock:
            raise OrderError(
                f"Not enough stock to confirm {order.reference}: {item.product_name} ({item.size}) "
                f"has {item.variant.stock} left, the order needs {item.quantity}."
            ) from None
    order.stock_deducted = True


def _return_stock(order, user):
    for item in order.items.select_related("variant"):
        if item.variant is not None:
            change_stock(item.variant, item.quantity, StockMovement.RETURN, order=order, user=user,
                         note=f"Order {order.reference} cancelled")
    order.stock_deducted = False


# --------------------------------------------------------------------------------------- status
@transaction.atomic
def set_order_status(order, new_status, user=None, note=""):
    """The only way an order's status should change (admin buttons, payments and the API all use it)."""
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if new_status not in locked.allowed_next_statuses():
        raise OrderError(
            f"Order {locked.reference} is {locked.get_status_display().lower()}, "
            f"so it can't be changed to {dict(Order.STATUS_CHOICES).get(new_status, new_status).lower()}."
        )
    if new_status == Order.CONFIRMED:
        _deduct_stock(locked, user)
    if new_status == Order.CANCELLED:
        if locked.stock_deducted:
            _return_stock(locked, user)
        if locked.payment_status in (Order.PAYMENT_PAID, Order.PARTIAL):
            locked.needs_review = True
            locked.review_reason = "Cancelled after payment - a refund may be due."
    if new_status == Order.PAID:
        locked.payment_status = Order.PAYMENT_PAID
    if new_status == Order.DELIVERED:
        if locked.is_cod and locked.payment_status != Order.PAYMENT_PAID:
            locked.payment_status = Order.PAYMENT_PAID  # cash collected at the door
        Delivery.objects.filter(order=locked).update(delivered_at=timezone.now())
    locked.status = new_status
    locked.save()
    OrderStatusEvent.objects.create(order=locked, status=new_status, note=note, created_by=user)
    for attr in ("status", "payment_status", "stock_deducted", "needs_review", "review_reason"):
        setattr(order, attr, getattr(locked, attr))
    transaction.on_commit(lambda: send_status_message(locked.pk, new_status))
    return locked


def confirm_order(order, user=None, note=""):
    return set_order_status(order, Order.CONFIRMED, user, note)


def cancel_order(order, user=None, note=""):
    return set_order_status(order, Order.CANCELLED, user, note)


# --------------------------------------------------------------------------------------- walk-in
@transaction.atomic
def record_walk_in_sale(*, country, lines, payment_method, user=None, customer_name="Walk-in customer", phone="",
                        prices=None, sold_at=None):
    """A sale made in the shop: take the stock off straight away and file it as delivered + paid.

    `prices` = the price actually charged per variant (bargaining). `sold_at` = a date in the past, for sales
    that were not recorded on the day. A sale below cost is flagged so the owner sees it."""
    order = create_order(country=country, lines=lines, customer_name=customer_name or "Walk-in customer",
                         phone=phone, payment_method=payment_method, source=Order.WALK_IN, user=user, prices=prices)
    _deduct_stock(order, user, StockMovement.WALK_IN_SALE)
    order.status = Order.DELIVERED
    order.payment_status = Order.PAYMENT_PAID
    below = [i.product_name for i in order.items.all() if i.unit_cost and i.unit_price < i.unit_cost]
    if below:
        order.needs_review = True
        order.review_reason = "Sold below cost: " + ", ".join(below)
    order.save()
    OrderStatusEvent.objects.create(order=order, status=Order.CONFIRMED, note="Walk-in sale", created_by=user)
    OrderStatusEvent.objects.create(order=order, status=Order.DELIVERED, note="Sold in the shop", created_by=user)
    Delivery.objects.filter(order=order).update(delivered_at=timezone.now())
    if sold_at:
        Order.objects.filter(pk=order.pk).update(created_at=sold_at)
        order.created_at = sold_at
    return order


@transaction.atomic
def void_walk_in_sale(order, user=None, note="Sale undone"):
    """Undo a shop sale recorded by mistake: the pairs go back on the shelf and the sale stops counting."""
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if locked.source != Order.WALK_IN:
        raise OrderError("Only shop sales can be undone this way. Online orders are cancelled from the order page.")
    if locked.status == Order.CANCELLED:
        raise OrderError("That sale was already undone.")
    if locked.stock_deducted:
        _return_stock(locked, user)
    locked.status = Order.CANCELLED
    locked.payment_status = Order.REFUNDED
    locked.needs_review = False
    locked.review_reason = ""
    locked.save()
    OrderStatusEvent.objects.create(order=locked, status=Order.CANCELLED, note=note, created_by=user)
    order.status = locked.status
    return locked


# --------------------------------------------------------------------------------------- messages
STATUS_MESSAGES = {
    Order.CONFIRMED: "Hi {name}, we've confirmed order {ref}. Track it here: {url}",
    Order.PAID: "Payment received for order {ref}. Thank you! Track it here: {url}",
    Order.PACKED: "Your order {ref} is packed. Track it here: {url}",
    Order.OUT_FOR_DELIVERY: "Your order {ref} is out for delivery. Track it here: {url}",
    Order.DELIVERED: "Order {ref} is delivered. Thank you for shopping with {shop}!",
    Order.CANCELLED: "Your order {ref} was cancelled. If that's a surprise, please contact us. {url}",
}


def send_status_message(order_id, status):
    order = Order.objects.select_related("country").get(pk=order_id)
    if order.source == Order.WALK_IN or status not in STATUS_MESSAGES:
        return
    from core.models import SiteSettings

    text = STATUS_MESSAGES[status].format(name=order.customer_name.split()[0], ref=order.reference,
                                          url=tracking_url(order), shop=SiteSettings.load().shop_name)
    notify.send_to_customer(order, text, template=f"status_{status}")


def notify_new_order(order_id):
    order = Order.objects.select_related("country").get(pk=order_id)
    text = (f"Thanks {order.customer_name.split()[0]}! We received order {order.reference} "
            f"({order.currency} {order.total:,}). Track it here: {tracking_url(order)}")
    notify.send_to_customer(order, text, template="order_placed", subject=f"We received order {order.reference}")
    if settings.OWNER_EMAIL:
        admin_url = f"{settings.SITE_URL}/{settings.ADMIN_URL}orders/order/{order.pk}/change/"
        body = (f"New order {order.reference}\n{order.customer_name} - {order.phone}\n"
                f"{order.currency} {order.total:,} - {order.payment_method_label}\n"
                f"{order.delivery_zone_name}\n\nOpen it: {admin_url}")
        notify.send_message(Message.EMAIL, settings.OWNER_EMAIL, body, subject=f"New order {order.reference}",
                            template="owner_new_order")
