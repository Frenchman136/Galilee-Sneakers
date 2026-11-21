import re

from django.conf import settings
from django.core.cache import cache
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

PAYMENT_METHOD_LABELS = {
    "mtn_momo": "MTN Mobile Money",
    "airtel_money": "Airtel Money",
    "mpesa": "M-Pesa",
    "card": "Card",
    "cash_on_delivery": "Cash on delivery",
    "cash": "Cash",  # walk-in sales only
}
MOBILE_MONEY_METHODS = ("mtn_momo", "airtel_money", "mpesa")
CUSTOMER_PAYMENT_METHODS = ("mtn_momo", "airtel_money", "mpesa", "card", "cash_on_delivery")


class Country(models.Model):
    """One row per country the shop sells in. Prices, delivery and payment methods hang off this."""

    code = models.CharField(max_length=2, unique=True, help_text="Two letters, e.g. UG or KE.")
    name = models.CharField(max_length=60)
    currency_code = models.CharField(max_length=3, help_text="UGX, KES ...")
    phone_prefix = models.CharField(max_length=5, help_text="With the plus sign, e.g. +256.")
    mobile_prefixes = models.CharField(
        max_length=20,
        default="7",
        help_text="First digit(s) a customer's number may start with after the country code, "
        "comma separated. Uganda: 7,3  Kenya: 1,7",
    )
    payment_methods = models.CharField(
        max_length=200,
        default="cash_on_delivery",
        help_text="Comma separated. Choose from: mtn_momo, airtel_money, mpesa, card, cash_on_delivery. "
        "'card' only works once a card gateway is connected.",
    )
    whatsapp_number = models.CharField(
        max_length=20, blank=True, help_text="International format, digits only, e.g. 256771234567."
    )
    cod_deposit = models.PositiveIntegerField(
        default=0,
        verbose_name="Cash on delivery deposit",
        help_text="Amount (in this country's currency) paid by Mobile Money to confirm a cash-on-delivery "
        "order. 0 = no deposit. A deposit cuts down fake orders.",
    )
    monthly_target = models.PositiveIntegerField(
        "Monthly sales goal", default=0, help_text="Optional. Shown on the dashboard as a progress ring. 0 = no goal.")
    free_delivery_threshold = models.PositiveIntegerField(
        default=0,
        help_text="Orders at or above this subtotal get free delivery. 0 = switched off.",
    )
    tax_rate = models.DecimalField(
        max_digits=4, decimal_places=2, default=0, help_text="Percent. Prices are shown tax-inclusive."
    )
    is_active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]
        verbose_name_plural = "countries"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = self.code.upper()
        super().save(*args, **kwargs)

    @property
    def code_lower(self):
        return self.code.lower()

    @property
    def payment_method_keys(self):
        keys = [k.strip() for k in self.payment_methods.split(",")]
        return [k for k in keys if k in CUSTOMER_PAYMENT_METHODS]

    def payment_method_choices(self):
        return [(k, PAYMENT_METHOD_LABELS[k]) for k in self.payment_method_keys]

    def normalize_phone(self, raw):
        """Return the number in +<country><9 digits> form, or None if it is not a valid local mobile."""
        digits = re.sub(r"[^\d+]", "", raw or "")
        prefix = self.phone_prefix.lstrip("+")
        if digits.startswith("+"):
            national = digits[1:]
            if not national.startswith(prefix):
                return None
            national = national[len(prefix):]
        elif digits.startswith("00" + prefix):
            national = digits[2 + len(prefix):]
        elif digits.startswith(prefix) and len(digits) == len(prefix) + 9:
            national = digits[len(prefix):]
        elif digits.startswith("0"):
            national = digits[1:]
        else:
            national = digits
        if not re.fullmatch(r"\d{9}", national):
            return None
        allowed = [p.strip() for p in self.mobile_prefixes.split(",") if p.strip()]
        if allowed and not any(national.startswith(p) for p in allowed):
            return None
        return f"{self.phone_prefix}{national}"


class DeliveryZone(models.Model):
    RIDER, COURIER, PICKUP = "rider", "courier", "pickup"
    METHOD_CHOICES = [
        (RIDER, "Rider (local delivery)"),
        (COURIER, "Courier (upcountry / cross-border)"),
        (PICKUP, "Pick up in the shop"),
    ]

    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name="zones")
    name = models.CharField(max_length=80, help_text="e.g. Kampala, Entebbe, Nairobi, Pick up in shop")
    method = models.CharField(max_length=10, choices=METHOD_CHOICES, default=RIDER)
    fee = models.PositiveIntegerField(default=0, help_text="In the country's currency. 0 for pick up.")
    estimated_days = models.CharField(max_length=40, blank=True, help_text='Shown to the customer, e.g. "1-2 days"')
    position = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["country", "position", "name"]

    def __str__(self):
        return f"{self.name} ({self.country.code})"


class SiteSettings(models.Model):
    """Single row: shop name, contact details and social links shown in the footer."""

    shop_name = models.CharField(max_length=60, default="Galilee Sneakers")
    tagline = models.CharField(max_length=140, default="Everyday shoes, delivered across Uganda and Kenya.")
    address = models.CharField(max_length=160, blank=True, default="Kampala, Uganda")
    phone = models.CharField(max_length=30, blank=True, default="+256 741 408191")
    email = models.EmailField(blank=True, default="galileesneakers@gmail.com")
    instagram_url = models.URLField(blank=True)
    tiktok_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    logo = models.ImageField(upload_to="brand/", blank=True, help_text="Shown on receipts and reports. Leave empty to use the built-in logo.")
    stamp = models.ImageField(upload_to="brand/", blank=True, help_text="Your shop stamp (PNG with a clear background works best). Printed on receipts and reports. Leave empty to use the built-in stamp.")
    receipt_footer = models.CharField(max_length=140, default="Thank you for shopping with us!", blank=True)

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj = cache.get("site_settings")
        if obj is None:
            from django.conf import settings

            obj, _ = cls.objects.get_or_create(pk=1, defaults={"shop_name": settings.SHOP_NAME})
            cache.set("site_settings", obj, 300)
        return obj


class Page(models.Model):
    """Simple editable pages: returns, delivery, privacy, terms, about, contact."""

    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=120)
    body = models.TextField(help_text="Plain text. A blank line starts a new paragraph.")
    is_published = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class Message(models.Model):
    """A log of every SMS / email the shop sends."""

    SMS, EMAIL = "sms", "email"
    channel = models.CharField(max_length=5, choices=[(SMS, "SMS"), (EMAIL, "Email")])
    to = models.CharField(max_length=160)
    subject = models.CharField(max_length=160, blank=True)
    body = models.TextField()
    template = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, default="queued")
    error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.channel} to {self.to}"


@receiver([post_save, post_delete], sender=Country)
def _clear_country_cache(sender, **kwargs):
    cache.delete("active_countries")


@receiver([post_save, post_delete], sender=SiteSettings)
def _clear_site_cache(sender, **kwargs):
    cache.delete("site_settings")


class Expense(models.Model):
    """Money the shop spends that is not the shoes themselves (rent, transport, ads...). Owner-only."""

    RENT, TRANSPORT, RIDER, ADS, PACKAGING, SALARY, UTILITIES, OTHER = (
        "rent", "transport", "rider", "ads", "packaging", "salary", "utilities", "other")
    CATEGORY_CHOICES = [
        (RENT, "Rent"), (TRANSPORT, "Transport"), (RIDER, "Rider / delivery"), (ADS, "Advertising"),
        (PACKAGING, "Packaging"), (SALARY, "Salaries"), (UTILITIES, "Electricity, water, internet"), (OTHER, "Other"),
    ]

    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="expenses",
                                help_text="Which shop's money: the amount is in this country's currency.")
    date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=OTHER)
    amount = models.PositiveIntegerField(help_text="Whole number in the country's currency.")
    note = models.CharField(max_length=160, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.get_category_display()} {self.country.currency_code} {self.amount:,} ({self.date})"
