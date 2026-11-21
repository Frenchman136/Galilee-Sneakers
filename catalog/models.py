from django.core.files.storage import default_storage
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.text import slugify

from . import images as imaging


class Category(models.Model):
    """Shoes > Sneakers / Boots / Heels ...  Clothing can be added later as another top-level category."""

    name = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    position = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name

    def descendant_ids(self):
        ids, frontier = [self.pk], [self.pk]
        for _ in range(4):
            frontier = list(Category.objects.filter(parent_id__in=frontier).values_list("pk", flat=True))
            if not frontier:
                break
            ids.extend(frontier)
        return ids

    @property
    def root(self):
        return self.parent if self.parent_id else self


class Brand(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    DRAFT, PUBLISHED, ARCHIVED = "draft", "published", "archived"
    STATUS_CHOICES = [(DRAFT, "Draft"), (PUBLISHED, "Published"), (ARCHIVED, "Archived")]
    GENDER_CHOICES = [("men", "Men"), ("women", "Women"), ("unisex", "Unisex"), ("kids", "Kids")]

    name = models.CharField(max_length=140)
    slug = models.SlugField(max_length=160, unique=True, help_text="Used in the web address and the photo folder.")
    brand = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.SET_NULL, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default="unisex")
    description = models.TextField(blank=True)
    fit_note = models.CharField(
        max_length=80, blank=True, help_text='Shown above the size picker, e.g. "Runs small - consider a size up".'
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=DRAFT, db_index=True)
    size_system = models.CharField(
        "Size type", max_length=6, default="EU",
        choices=[("EU", "EU (e.g. 42)"), ("UK", "UK"), ("US", "US"), ("LETTER", "S / M / L"), ("ONE", "One size")],
        help_text="Which sizes you use for this shoe. Choose once; every size below follows it.")
    is_new_arrival = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False, help_text="Big dark banner on the home page.")
    is_hero = models.BooleanField(default=False, help_text="Main picture at the top of the home page.")
    attributes = models.JSONField(
        default=dict, blank=True, help_text='Extra details, e.g. {"material": "Leather", "sole": "Rubber"}.'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "shoe"
        verbose_name_plural = "shoes"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:150] or "product"
            slug, n = base, 2
            while Product.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    # --- helpers that use prefetched data when the queryset provided it -------------------------
    @property
    def gallery_images(self):
        if hasattr(self, "gallery"):
            return self.gallery
        return list(self.images.order_by("position", "id"))

    @property
    def primary_image(self):
        images = self.gallery_images
        for image in images:
            if image.is_primary:
                return image
        return images[0] if images else None

    @property
    def hover_image(self):
        images, primary = self.gallery_images, self.primary_image
        others = [i for i in images if primary is None or i.pk != primary.pk]
        for image in others:
            if image.is_hover:
                return image
        return others[0] if others else None

    @property
    def variants_active(self):
        if hasattr(self, "active_variants"):
            return self.active_variants
        return list(self.variants.filter(is_active=True))

    @property
    def total_stock(self):
        return sum(v.stock for v in self.variants_active)

    @property
    def is_sold_out(self):
        return self.total_stock == 0

    @property
    def is_on_sale(self):
        sale, price = getattr(self, "p_sale", None), getattr(self, "p_price", None)
        return sale is not None and price is not None and sale < price


class ProductPrice(models.Model):
    """The price in one country, typed by the owner (no automatic currency conversion)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prices")
    country = models.ForeignKey("core.Country", on_delete=models.CASCADE, related_name="prices")
    price = models.PositiveIntegerField("Selling price", help_text="What the customer pays, e.g. 120000.")
    sale_price = models.PositiveIntegerField("Offer price", null=True, blank=True, help_text="Optional. A lower price to show as a discount.")
    cost = models.PositiveIntegerField(
        "Cost", default=0, help_text="What you paid for one pair. Customers never see this.")

    class Meta:
        unique_together = [("product", "country")]

    @property
    def profit_per_pair(self):
        return self.current - self.cost if self.cost else None

    @property
    def margin_percent(self):
        """Profit as a share of the selling price (what is left of each 100 you take in)."""
        return round(100 * (self.current - self.cost) / self.current, 1) if self.cost and self.current else None

    def __str__(self):
        return f"{self.product} - {self.country.currency_code} {self.price:,}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.sale_price is not None and self.price is not None and self.sale_price >= self.price:
            raise ValidationError({"sale_price": "The sale price must be lower than the normal price."})

    @property
    def current(self):
        if self.sale_price is not None and self.sale_price < self.price:
            return self.sale_price
        return self.price


class Variant(models.Model):
    """One row per size + colour of a product, each with its own stock count."""

    EU, UK, US, LETTER, ONE = "EU", "UK", "US", "LETTER", "ONE"
    SIZE_SYSTEMS = [(EU, "EU"), (UK, "UK"), (US, "US"), (LETTER, "S / M / L"), (ONE, "One size")]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    sku = models.CharField(max_length=60, unique=True, editable=False)
    size = models.CharField("Size", max_length=10, help_text='"42" for shoes, "M" for clothes.')
    size_system = models.CharField(max_length=6, choices=SIZE_SYSTEMS, default=EU)
    color = models.CharField("Colour", max_length=40, blank=True)
    stock = models.PositiveIntegerField(default=0, editable=False, help_text="Change it with 'Stock change', not by typing.")
    low_stock_at = models.PositiveSmallIntegerField("Warn me at", default=3, help_text="Warn me when this many pairs or fewer are left.")
    is_active = models.BooleanField("Show on website", default=True)

    class Meta:
        ordering = ["product", "color", "id"]
        unique_together = [("product", "size", "color")]
        verbose_name = "size and stock"
        verbose_name_plural = "sizes and stock"

    def __str__(self):
        parts = [self.product.name, self.size_label]
        if self.color:
            parts.append(self.color)
        return " / ".join(parts)

    def save(self, *args, **kwargs):
        if self._state.adding and self.size_system == self.EU and self.product_id:
            self.size_system = self.product.size_system  # sizes follow the shoe's size type
        if not self.sku:
            self.sku = self._make_sku()
        super().save(*args, **kwargs)

    def _make_sku(self):
        parts = [
            slugify(self.product.slug)[:10].strip("-").upper(),
            slugify(self.color)[:3].upper(),
            slugify(self.size).upper(),
        ]
        base = "-".join(p for p in parts if p) or "SKU"
        sku, n = base, 2
        while Variant.objects.filter(sku=sku).exists():
            sku, n = f"{base}-{n}", n + 1
        return sku

    @property
    def size_label(self):
        if self.size_system == self.ONE:
            return "One size"
        if self.size_system in (self.EU, self.UK, self.US):
            return f"{self.size_system} {self.size}"
        return self.size

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def is_low(self):
        return 0 < self.stock <= self.low_stock_at


class ProductImage(models.Model):
    """A product photo. Only the generated WebP sizes are stored; `base_path` names them:

        shoes/<product-slug>/<product-slug>-<label>-<nn>-<width>w.webp
    """

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    base_path = models.CharField(max_length=255, editable=False)
    widths = models.JSONField(default=list, editable=False)
    placeholder_color = models.CharField(max_length=7, default="#e8e8ed", editable=False)
    color = models.CharField(max_length=40, blank=True, help_text="Which colour this photo shows (optional).")
    alt_text = models.CharField(max_length=160, blank=True)
    position = models.PositiveSmallIntegerField(default=0, help_text="Gallery order. 0 = put it last.")
    is_primary = models.BooleanField(default=False, help_text="The photo on product cards.")
    is_hover = models.BooleanField(default=False, help_text="The photo that appears when hovering a card.")
    focus_x = models.PositiveSmallIntegerField(
        default=50, validators=[MaxValueValidator(100)], help_text="Crop centre, left (0) to right (100)."
    )
    focus_y = models.PositiveSmallIntegerField(
        default=50, validators=[MaxValueValidator(100)], help_text="Crop centre, top (0) to bottom (100)."
    )
    zoom = models.PositiveSmallIntegerField(
        default=100,
        validators=[MinValueValidator(100), MaxValueValidator(400)],
        help_text="100 = whole photo, 200 = zoom in twice as far.",
    )

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.base_path or f"Photo for {self.product}"

    # --- URLs -------------------------------------------------------------------------------------
    def path(self, width):
        return f"{self.base_path}-{width}w.webp"

    def url(self, width):
        return default_storage.url(self.path(width))

    def best_width(self, target):
        """Smallest generated size that is at least `target`, otherwise the largest we have."""
        widths = sorted(self.widths or [])
        if not widths:
            return target
        for w in widths:
            if w >= target:
                return w
        return widths[-1]

    def srcset(self, targets):
        chosen = sorted({self.best_width(t) for t in targets})
        return ", ".join(f"{self.url(w)} {w}w" for w in chosen)

    @property
    def max_width(self):
        return max(self.widths) if self.widths else 0

    @property
    def is_dark(self):
        hex_color = self.placeholder_color.lstrip("#")
        try:
            r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return False
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 < 0.5

    # --- creating / re-cropping -------------------------------------------------------------------
    def all_paths(self):
        return [self.path(w) for w in (self.widths or [])] + [f"{self.base_path}-src.webp"]

    def _render_and_store(self, img):
        files, meta = imaging.render_variants(img, self.focus_x, self.focus_y, self.zoom)
        # remove sizes from an earlier crop that no longer apply
        for old in set(self.widths or []) - set(meta["widths"]):
            default_storage.delete(self.path(old))
        for suffix, data in files.items():
            imaging.store(f"{self.base_path}{suffix}", data)
        self.widths = meta["widths"]
        self.placeholder_color = meta["placeholder_color"]

    @classmethod
    def create_from_upload(cls, product, upload, *, color="", alt_text="", position=0, is_primary=False,
                           is_hover=False, focus_x=50, focus_y=50, zoom=100):
        """`upload` is a file object or an already validated PIL image."""
        img = upload if hasattr(upload, "convert") else imaging.open_upload(upload)
        img = imaging.limit_source(img)
        if not position:
            position = (cls.objects.filter(product=product).aggregate(m=models.Max("position"))["m"] or 0) + 1
        label = "main" if is_primary else "hover" if is_hover else (slugify(color) or "photo")
        folder = f"{product.category.root.slug}/{product.slug}"
        while True:
            base = f"{folder}/{product.slug}-{label}-{position:02d}"
            if not cls.objects.filter(base_path=base).exists():
                break
            position += 1
        obj = cls(product=product, base_path=base, color=color, alt_text=alt_text or product.name,
                  position=position, is_primary=is_primary, is_hover=is_hover,
                  focus_x=focus_x, focus_y=focus_y, zoom=zoom)
        imaging.store(f"{base}-src.webp", imaging.encode_webp(img, 85))
        obj._render_and_store(img)
        obj.save()
        return obj

    def replace_source(self, upload):
        img = upload if hasattr(upload, "convert") else imaging.open_upload(upload)
        img = imaging.limit_source(img)
        imaging.store(f"{self.base_path}-src.webp", imaging.encode_webp(img, 85))
        self._render_and_store(img)

    def regenerate(self):
        """Re-cut the sizes from the stored source after the crop settings changed."""
        self._render_and_store(imaging.read_stored(f"{self.base_path}-src.webp"))

    def delete_files(self):
        for path in self.all_paths():
            try:
                default_storage.delete(path)
            except Exception:  # noqa: BLE001 - a missing file must not block deleting the row
                pass

    def save(self, *args, **kwargs):
        siblings = ProductImage.objects.filter(product_id=self.product_id).exclude(pk=self.pk)
        if not self.is_primary and not siblings.filter(is_primary=True).exists():
            self.is_primary = True  # the first photo becomes the card photo
        super().save(*args, **kwargs)
        if self.is_primary:
            siblings.filter(is_primary=True).update(is_primary=False)
        if self.is_hover:
            siblings.filter(is_hover=True).update(is_hover=False)


@receiver(post_delete, sender=ProductImage)
def _delete_image_files(sender, instance, **kwargs):
    instance.delete_files()


class SizeChart(models.Model):
    """Size conversion rows shown in the 'Size guide' sheet. Leave category empty for a chart that applies everywhere."""

    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.CASCADE, related_name="size_rows")
    eu = models.CharField("EU", max_length=6)
    uk = models.CharField("UK", max_length=6, blank=True)
    us = models.CharField("US", max_length=6, blank=True)
    foot_length_cm = models.DecimalField("Foot length (cm)", max_digits=4, decimal_places=1, null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["category", "position", "id"]

    def __str__(self):
        return f"EU {self.eu} = UK {self.uk} = US {self.us}"
