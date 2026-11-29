"""All stock changes go through change_stock(), whether they come from the website, the admin or a walk-in sale.
That keeps the numbers right and writes the history."""
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from catalog.models import Variant

from .models import StockAlert, StockMovement


class InsufficientStock(Exception):
    pass


@transaction.atomic
def change_stock(variant, amount, reason, order=None, user=None, note=""):
    """Add (+) or remove (-) stock. Locks the row so two buyers cannot take the last pair."""
    locked = Variant.objects.select_for_update(of=("self",)).select_related("product").get(pk=variant.pk)
    before = locked.stock
    after = before + amount
    if after < 0:
        raise InsufficientStock(f"Not enough stock: {locked} has {before}, tried to remove {-amount}.")
    Variant.objects.filter(pk=locked.pk).update(stock=after)
    movement = StockMovement.objects.create(
        variant=locked, change=amount, stock_after=after, reason=reason, order=order, note=note, created_by=user
    )
    variant.stock = after  # keep the caller's object in step
    if before == 0 and after > 0:
        transaction.on_commit(lambda: notify_back_in_stock(locked.pk))
    return movement


def restock(variant, amount, user=None, note=""):
    return change_stock(variant, amount, StockMovement.RESTOCK, user=user, note=note)


def notify_back_in_stock(variant_id):
    """Tell everyone who asked to be told about this size (once)."""
    from core.models import Message
    from core.notify import send_message
    from django.conf import settings

    variant = Variant.objects.select_related("product").get(pk=variant_id)
    if variant.product.status != "published" or not variant.is_active:
        return
    alerts = StockAlert.objects.filter(variant=variant, notified_at__isnull=True).select_related("country")
    for alert in alerts:
        cc = alert.country.code_lower if alert.country else settings.DEFAULT_COUNTRY
        link = f"{settings.SITE_URL}{reverse('catalog:product', args=[cc, variant.product.slug])}"
        text = f"Good news: {variant.product.name} ({variant.size_label}) is back in stock. {link}"
        channel = Message.EMAIL if "@" in alert.contact else Message.SMS
        send_message(channel, alert.contact, text, subject="Back in stock", template="back_in_stock")
        alert.notified_at = timezone.now()
        alert.save(update_fields=["notified_at"])


def low_stock_variants():
    """Active sizes of published products that are running out (but not yet gone)."""
    return (
        Variant.objects.filter(is_active=True, product__status="published", stock__gt=0, stock__lte=F("low_stock_at"))
        .select_related("product")
        .order_by("stock", "product__name")
    )
