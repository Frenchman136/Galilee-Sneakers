from django.conf import settings
from django.db import models


class StockMovement(models.Model):
    """The stock history. Every change to a size's stock writes one row; rows are never edited."""

    RESTOCK, ONLINE_SALE, WALK_IN_SALE, RETURN, CORRECTION = (
        "restock",
        "online_sale",
        "walk_in_sale",
        "return",
        "correction",
    )
    REASON_CHOICES = [
        (RESTOCK, "Restock"),
        (ONLINE_SALE, "Online sale"),
        (WALK_IN_SALE, "Walk-in sale"),
        (RETURN, "Return / cancelled order"),
        (CORRECTION, "Correction"),
    ]

    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT, related_name="movements")
    change = models.IntegerField(help_text="+10 restock, -1 sale, +1 return ...")
    stock_after = models.PositiveIntegerField()
    reason = models.CharField(max_length=15, choices=REASON_CHOICES)
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="stock_movements")
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.variant} {self.change:+d}"


class StockAlert(models.Model):
    """A customer asked to be told when a sold-out size is back."""

    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE, related_name="alerts")
    contact = models.CharField(max_length=120, help_text="Phone number or email")
    country = models.ForeignKey("core.Country", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("variant", "contact")]

    def __str__(self):
        return f"{self.contact} waiting for {self.variant}"
