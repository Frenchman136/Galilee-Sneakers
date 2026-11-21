from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html
from unfold.widgets import UnfoldAdminIntegerFieldWidget, UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget
from unfold.admin import ModelAdmin, TabularInline

from inventory.models import StockMovement
from inventory.services import change_stock

from . import images as imaging
from . import services
from .models import Brand, Category, Product, ProductImage, ProductPrice, SizeChart, Variant


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ("__str__", "position", "is_active")
    list_editable = ("position", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Brand)
class BrandAdmin(ModelAdmin):
    list_display = ("name",)
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(SizeChart)
class SizeChartAdmin(ModelAdmin):
    list_display = ("eu", "uk", "us", "foot_length_cm", "category", "position")
    list_editable = ("uk", "us", "foot_length_cm", "position")
    list_filter = ("category",)


# ------------------------------------------------------------------------------------ inlines
class PriceForm(forms.ModelForm):
    """Three ways to set the selling price:  1) type it,  2) cost + a profit amount,  3) cost + a profit percentage.
    The page shows the price and your profit live while you type (price_helper.js); the server works it out again."""

    pricing = forms.ChoiceField(
        label="How to set the price", initial="type", required=False,
        choices=[("type", "I type the selling price"), ("amount", "Cost + profit amount"), ("percent", "Cost + profit %")],
        widget=UnfoldAdminSelectWidget)
    profit_value = forms.DecimalField(
        label="Profit", required=False, min_value=0, max_digits=9, decimal_places=1, widget=UnfoldAdminTextInputWidget(attrs={"inputmode": "decimal", "placeholder": "amount or %"}),
        help_text="Only needed if you chose cost + profit.")

    class Meta:
        model = ProductPrice
        fields = ("country", "cost", "price", "sale_price")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["price"].required = False

    def clean(self):
        data = super().clean()
        mode, cost, value = data.get("pricing") or "type", data.get("cost") or 0, data.get("profit_value")
        if mode in ("amount", "percent"):
            if not cost:
                raise forms.ValidationError("Enter what the shoe cost you first, so the price can be worked out.")
            if value is None:
                raise forms.ValidationError("Enter the profit you want (an amount or a percent).")
            data["price"] = round(cost + value) if mode == "amount" else round(cost * (1 + value / 100))
        elif not data.get("price") and data.get("country"):
            raise forms.ValidationError("Enter the selling price (what the customer pays).")
        if data.get("price") is not None:
            self.instance.price = data["price"]
        return data

    def save(self, commit=True):
        self.instance.price = self.cleaned_data["price"]
        return super().save(commit)


class PriceInline(TabularInline):
    model = ProductPrice
    form = PriceForm
    extra = 0
    fields = ("country", "cost", "pricing", "profit_value", "price", "sale_price", "profit_now")
    verbose_name = "price"
    verbose_name_plural = "Prices: what you paid and what customers pay"
    readonly_fields = ("profit_now",)

    def get_fields(self, request, obj=None):
        from dashboard.analytics import can_see_profit

        if can_see_profit(request.user):
            return self.fields
        return ("country", "price", "sale_price")  # staff never see what the shoes cost

    def get_readonly_fields(self, request, obj=None):
        from dashboard.analytics import can_see_profit

        return self.readonly_fields if can_see_profit(request.user) else ()

    @admin.display(description="Profit now")
    def profit_now(self, obj):
        if obj and obj.pk and obj.cost:
            return f"{obj.profit_per_pair:,} per pair ({obj.margin_percent}% of the price)"
        return "-"


class ImageForm(forms.ModelForm):
    upload = forms.ImageField(
        required=False, label="Photo",
        help_text="JPG, PNG or WebP, at least 800 px wide, under 8 MB. Sizes are made automatically.",
    )

    class Meta:
        model = ProductImage
        fields = ("color", "alt_text", "position", "is_primary", "is_hover", "focus_x", "focus_y", "zoom")

    def clean_upload(self):
        upload = self.cleaned_data.get("upload")
        self._image = None
        if upload:
            self._image = imaging.open_upload(upload)  # raises ValidationError with a friendly message
        return upload

    def clean(self):
        data = super().clean()
        if self.instance.pk is None and not data.get("upload") and self.has_changed():
            raise ValidationError("Choose a photo to upload.")
        return data

    def save(self, commit=True):
        obj = self.instance
        crop_changed = any(f in self.changed_data for f in ("focus_x", "focus_y", "zoom"))
        if obj.pk is None:
            if self._image is None:
                return obj
            return ProductImage.create_from_upload(
                obj.product, self._image, color=self.cleaned_data.get("color", ""),
                alt_text=self.cleaned_data.get("alt_text", ""), position=self.cleaned_data.get("position") or 0,
                is_primary=self.cleaned_data.get("is_primary", False), is_hover=self.cleaned_data.get("is_hover", False),
                focus_x=self.cleaned_data["focus_x"], focus_y=self.cleaned_data["focus_y"], zoom=self.cleaned_data["zoom"],
            )
        obj = super().save(commit=False)
        if self._image is not None:
            obj.replace_source(self._image)
        elif crop_changed:
            obj.regenerate()
        obj.save()
        return obj


class ImageInline(TabularInline):
    model = ProductImage
    form = ImageForm
    extra = 1
    fields = ("preview", "upload", "color", "alt_text", "position", "is_primary", "is_hover", "focus_x", "focus_y", "zoom")
    readonly_fields = ("preview",)

    @admin.display(description="Current")
    def preview(self, obj):
        if obj and obj.pk and obj.widths:
            return format_html('<img src="{}" style="height:56px;width:56px;border-radius:8px;object-fit:cover">', obj.url(obj.best_width(200)))
        return "-"


class VariantForm(forms.ModelForm):
    stock_change = forms.IntegerField(
        required=False, label="Add or remove pairs", widget=UnfoldAdminIntegerFieldWidget(attrs={"placeholder": "+0"}),
        help_text="Normally use Receive stock. Here: +2 adds two pairs, -1 removes one (e.g. damaged). Empty = no change.",
    )

    class Meta:
        model = Variant
        fields = ("size", "color", "low_stock_at", "is_active")

    def clean_stock_change(self):
        amount = self.cleaned_data.get("stock_change")
        if amount and self.instance.pk and self.instance.stock + amount < 0:
            raise ValidationError(f"Only {self.instance.stock} in stock, so you can't remove {-amount}.")
        if amount and not self.instance.pk and amount < 0:
            raise ValidationError("Start with zero or more.")
        return amount


class VariantInline(TabularInline):
    model = Variant
    form = VariantForm
    extra = 0
    fields = ("size", "color", "stock_display", "stock_change", "low_stock_at", "is_active")
    readonly_fields = ("stock_display",)
    verbose_name = "size"
    verbose_name_plural = "Sizes and stock"

    @admin.display(description="Pairs now")
    def stock_display(self, obj):
        return obj.stock if obj and obj.pk else "-"


# ------------------------------------------------------------------------------------ product
@admin.register(Product)
class ProductAdmin(ModelAdmin):
    list_display = ("thumb", "name", "brand", "category", "status", "stock_total", "flags")
    list_display_links = ("thumb", "name")
    list_filter = ("status", "category", "brand", "gender", "is_new_arrival")
    search_fields = ("name", "brand__name", "variants__sku")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [PriceInline, ImageInline, VariantInline]
    actions = ["publish_selected", "unpublish_selected", "archive_selected"]
    list_per_page = 30
    fieldsets = (
        ("The shoe", {"fields": ("name", "slug", "brand", "category", "gender", "size_system", "status")}),
        ("Description (what customers read)", {"fields": ("description", "fit_note", "attributes")}),
        ("Show it on the home page?", {"fields": ("is_new_arrival", "is_featured", "is_hero")}),
    )

    class Media:
        js = ("admin/price_helper.js",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("brand", "category").prefetch_related("variants", "images")

    @admin.display(description="")
    def thumb(self, obj):
        image = obj.primary_image if obj.pk else None
        if image and image.widths:
            return format_html('<img src="{}" style="height:44px;width:44px;border-radius:10px;object-fit:cover">', image.url(image.best_width(200)))
        return "-"

    @admin.display(description="Stock")
    def stock_total(self, obj):
        total = sum(v.stock for v in obj.variants.all() if v.is_active)
        if total == 0:
            return format_html('<span style="color:#d70015;font-weight:600">Sold out</span>')
        return total

    @admin.display(description="Tags")
    def flags(self, obj):
        tags = [t for t, on in (("New", obj.is_new_arrival), ("Featured", obj.is_featured), ("Hero", obj.is_hero)) if on]
        return ", ".join(tags) or "-"

    def save_formset(self, request, form, formset, change):
        if formset.model is not Variant:
            formset.save()
            return
        formset.save()
        for f in formset.forms:
            data = getattr(f, "cleaned_data", None) or {}
            amount = data.get("stock_change")
            if amount and f.instance.pk and not data.get("DELETE"):
                reason = StockMovement.RESTOCK if amount > 0 else StockMovement.CORRECTION
                change_stock(f.instance, amount, reason, user=request.user, note="Changed in admin")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        product = form.instance
        if product.status == Product.PUBLISHED:
            problems = services.can_publish(product)
            if problems:
                product.status = Product.DRAFT
                product.save(update_fields=["status", "updated_at"])
                messages.warning(request, "Saved as a draft, not live yet: " + " ".join(problems))

    @admin.action(description="Publish selected products")
    def publish_selected(self, request, queryset):
        done = 0
        for product in queryset:
            ok, problems = services.publish(product)
            if ok:
                done += 1
            else:
                messages.warning(request, f"{product.name}: " + " ".join(problems))
        if done:
            messages.success(request, f"{done} product(s) are now live.")

    @admin.action(description="Take selected products off the site (draft)")
    def unpublish_selected(self, request, queryset):
        queryset.update(status=Product.DRAFT)

    @admin.action(description="Archive selected products")
    def archive_selected(self, request, queryset):
        queryset.update(status=Product.ARCHIVED)


@admin.register(Variant)
class VariantAdmin(ModelAdmin):
    """The 'what's running out?' view. Change stock from the product page, or with the action here."""

    list_display = ("product", "size_label", "color", "stock", "low_flag", "sku", "is_active")
    list_filter = ("is_active", "product__category", "product__brand")
    search_fields = ("product__name", "sku", "color")
    ordering = ("stock", "product__name")
    list_select_related = ("product",)
    actions = ["add_five", "add_ten"]

    def has_add_permission(self, request):
        return False  # sizes are added on the product page

    @admin.display(description="Status")
    def low_flag(self, obj):
        if obj.stock == 0:
            return format_html('<span style="color:#d70015;font-weight:600">Sold out</span>')
        if obj.is_low:
            return format_html('<span style="color:#b25e00;font-weight:600">Low</span>')
        return "OK"

    def _add(self, request, queryset, amount):
        for v in queryset:
            change_stock(v, amount, StockMovement.RESTOCK, user=request.user, note="Quick restock in admin")
        messages.success(request, f"Added {amount} to {queryset.count()} size(s).")

    @admin.action(description="Restock +5")
    def add_five(self, request, queryset):
        self._add(request, queryset, 5)

    @admin.action(description="Restock +10")
    def add_ten(self, request, queryset):
        self._add(request, queryset, 10)
