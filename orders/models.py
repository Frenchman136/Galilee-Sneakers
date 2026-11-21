import secrets

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import models

from core.models import MOBILE_MONEY_METHODS, PAYMENT_METHOD_LABELS


def make_tracking_token():
    return secrets.token_urlsafe(24)


class Cart(models.Model):
    session_key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart {self.session_key[:8]}"


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE)
    quantity = models.PositiveSmallIntegerField(default=1)

    class Meta:
        unique_together = [("cart", "variant")]
        ordering = ["id"]


class Order(models.Model):
    PENDING, CONFIRMED, PAID, PACKED, OUT_FOR_DELIVERY, DELIVERED, CANCELLED = (
        "pending",
        "confirmed",
        "paid",
        "packed",
        "out_for_delivery",
        "delivered",
        "cancelled",
    )
    STATUS_CHOICES = [
        (PENDING, "Pending"),
        (CONFIRMED, "Confirmed"),
        (PAID, "Paid"),
        (PACKED, "Packed"),
        (OUT_FOR_DELIVERY, "Out for delivery"),
        (DELIVERED, "Delivered"),
        (CANCELLED, "Cancelled"),
    ]
    # Which status may follow which. 'paid' is optional (cash on delivery is paid at the door).
    NEXT_STATUSES = {
        PENDING: [CONFIRMED, CANCELLED],
        CONFIRMED: [PAID, PACKED, CANCELLED],
        PAID: [PACKED, CANCELLED],
        PACKED: [OUT_FOR_DELIVERY, DELIVERED, CANCELLED],
        OUT_FOR_DELIVERY: [DELIVERED, CANCELLED],
        DELIVERED: [],
        CANCELLED: [],
    }

    UNPAID, PAYMENT_PAID, FAILED, REFUNDED, PARTIAL = "unpaid", "paid", "failed", "refunded", "partial"
    PAYMENT_STATUS_CHOICES = [
        (UNPAID, "Unpaid"),
        (PAYMENT_PAID, "Paid"),
        (PARTIAL, "Part paid"),
        (FAILED, "Payment failed"),
        (REFUNDED, "Refunded"),
    ]
    ONLINE, WALK_IN = "online", "walk_in"
    SOURCE_CHOICES = [(ONLINE, "Online"), (WALK_IN, "Walk-in")]

    reference = models.CharField(max_length=24, unique=True)
    tracking_token = models.CharField(max_length=64, unique=True, default=make_tracking_token)
    country = models.ForeignKey("core.Country", on_delete=models.PROTECT, related_name="orders")
    currency = models.CharField(max_length=3)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    customer_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    delivery_zone = models.ForeignKey("core.DeliveryZone", null=True, blank=True, on_delete=models.SET_NULL)
    delivery_zone_name = models.CharField(max_length=80, blank=True)
    delivery_estimate = models.CharField(max_length=40, blank=True)
    delivery_address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    subtotal = models.PositiveIntegerField(default=0)
    delivery_fee = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    deposit_amount = models.PositiveIntegerField(default=0, help_text="Paid up front for cash-on-delivery orders.")
    payment_method = models.CharField(max_length=20, choices=[(k, v) for k, v in PAYMENT_METHOD_LABELS.items()])
    payment_status = models.CharField(max_length=10, choices=PAYMENT_STATUS_CHOICES, default=UNPAID)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=ONLINE)
    stock_deducted = models.BooleanField(default=False)
    needs_review = models.BooleanField(default=False, help_text="Something odd happened (e.g. wrong payment amount).")
    review_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.reference

    # --- payment helpers --------------------------------------------------------------------------
    @property
    def is_cod(self):
        return self.payment_method == "cash_on_delivery"

    @property
    def is_mobile_money(self):
        return self.payment_method in MOBILE_MONEY_METHODS

    @property
    def amount_due_now(self):
        """What must be paid online before the order is confirmed (0 for plain cash on delivery)."""
        if self.is_cod:
            return self.deposit_amount
        if self.is_mobile_money or self.payment_method == "card":
            return self.total
        return 0

    @property
    def balance_on_delivery(self):
        return self.total - self.deposit_amount if self.is_cod else 0

    @property
    def payment_method_label(self):
        return PAYMENT_METHOD_LABELS.get(self.payment_method, self.payment_method)

    def allowed_next_statuses(self):
        return list(self.NEXT_STATUSES.get(self.status, []))

    # --- customer timeline ------------------------------------------------------------------------
    def timeline(self):
        """Steps for the tracking page: [{key, label, state: done|current|todo, at, note}]."""
        events = {}
        for event in self.events.all():
            events.setdefault(event.status, event)
        pickup = hasattr(self, "delivery") and self.delivery.method == "pickup"
        labels = {
            self.PENDING: "Order placed",
            self.CONFIRMED: "Confirmed",
            self.PAID: "Paid",
            self.PACKED: "Ready for pickup" if pickup else "Packed",
            self.OUT_FOR_DELIVERY: "Out for delivery",
            self.DELIVERED: "Collected" if pickup else "Delivered",
        }
        order = [self.PENDING, self.CONFIRMED, self.PAID, self.PACKED, self.OUT_FOR_DELIVERY, self.DELIVERED]
        steps = []
        for key in order:
            if key == self.PAID and key not in events and self.is_cod:
                continue  # cash on delivery is paid at the door
            if key == self.OUT_FOR_DELIVERY and pickup and key not in events:
                continue
            ev = events.get(key)
            steps.append({"key": key, "label": labels[key], "state": "done" if ev else "todo",
                          "at": ev.created_at if ev else None, "note": ev.note if ev else ""})
        done = [s for s in steps if s["state"] == "done"]
        if self.status != self.CANCELLED and done:
            if done[-1] is not steps[-1]:
                done[-1]["state"] = "current"
            else:
                done[-1]["state"] = "done"
        if self.status == self.CANCELLED:
            ev = events.get(self.CANCELLED)
            steps.append({"key": "cancelled", "label": "Cancelled", "state": "cancelled",
                          "at": ev.created_at if ev else None, "note": ev.note if ev else ""})
        return steps


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey("catalog.Variant", null=True, blank=True, on_delete=models.SET_NULL)
    # Copied at purchase time, so an old order never changes when a product is edited later.
    product_name = models.CharField(max_length=140)
    brand_name = models.CharField(max_length=80, blank=True)
    size = models.CharField(max_length=30)
    color = models.CharField(max_length=40, blank=True)
    sku = models.CharField(max_length=60, blank=True)
    unit_price = models.PositiveIntegerField()
    unit_cost = models.PositiveIntegerField(default=0, help_text="What the pair cost the shop, copied at the time of sale.")
    quantity = models.PositiveSmallIntegerField()
    image_base = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.quantity} x {self.product_name} ({self.size})"

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    @property
    def line_profit(self):
        return (self.unit_price - self.unit_cost) * self.quantity if self.unit_cost else None

    @property
    def thumb_url(self):
        return default_storage.url(f"{self.image_base}-200w.webp") if self.image_base else ""


class OrderStatusEvent(models.Model):
    """One row per status change: this is what the customer's tracking timeline reads."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=20)
    note = models.CharField(max_length=200, blank=True, help_text="Shown to the customer.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.order} -> {self.status}"


class Delivery(models.Model):
    RIDER, COURIER, PICKUP = "rider", "courier", "pickup"
    METHOD_CHOICES = [(RIDER, "Rider"), (COURIER, "Courier"), (PICKUP, "Pick up")]

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="delivery")
    method = models.CharField(max_length=10, choices=METHOD_CHOICES, default=RIDER)
    rider_name = models.CharField(max_length=80, blank=True)
    rider_phone = models.CharField(max_length=20, blank=True)
    courier_name = models.CharField(max_length=80, blank=True)
    courier_tracking_number = models.CharField(max_length=80, blank=True)
    courier_tracking_url = models.URLField(blank=True)
    estimated_delivery_date = models.DateField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "deliveries"

    def __str__(self):
        return f"Delivery for {self.order}"


class Payment(models.Model):
    PENDING, SUCCEEDED, FAILED = "pending", "succeeded", "failed"
    STATUS_CHOICES = [(PENDING, "Pending"), (SUCCEEDED, "Succeeded"), (FAILED, "Failed")]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    provider = models.CharField(max_length=30)
    method = models.CharField(max_length=20)
    reference = models.CharField(max_length=80, unique=True)
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    phone = models.CharField(max_length=20, blank=True)
    raw_response = models.JSONField(default=dict, blank=True)
    refunded_amount = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider} {self.reference}"


class ProcessedWebhook(models.Model):
    """Payment providers often send the same message twice. Remembering event ids makes repeats harmless."""

    provider = models.CharField(max_length=30)
    event_id = models.CharField(max_length=120)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("provider", "event_id")]
