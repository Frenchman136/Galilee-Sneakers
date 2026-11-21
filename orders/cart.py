"""The shopping bag. It lives in the database, tied to the visitor's session, so nobody has to register to buy."""
from django.db.models import Prefetch
from django.urls import reverse

from catalog.models import Product, ProductImage, ProductPrice
from inventory.models import StockAlert  # noqa: F401  (kept so migrations see the app order)

from .models import Cart, CartItem

MAX_PER_ITEM = 10


class CartError(Exception):
    """Safe to show to the customer."""


def get_cart(request, create=True):
    key = request.session.session_key
    if not key:
        if not create:
            return None
        request.session.save()
        key = request.session.session_key
    cart = Cart.objects.filter(session_key=key).first()
    if cart is None and create:
        cart = Cart.objects.create(session_key=key)
    return cart


def _items(cart, country):
    return list(
        CartItem.objects.filter(cart=cart)
        .select_related("variant__product__brand")
        .prefetch_related(
            Prefetch("variant__product__images", queryset=ProductImage.objects.order_by("position", "id"), to_attr="gallery"),
            Prefetch("variant__product__prices", queryset=ProductPrice.objects.filter(country=country), to_attr="country_prices"),
        )
    )


def add_item(cart, variant, quantity, country):
    if not 1 <= quantity <= MAX_PER_ITEM:
        raise CartError(f"Choose between 1 and {MAX_PER_ITEM}.")
    product = variant.product
    if not variant.is_active or product.status != Product.PUBLISHED:
        raise CartError("This item is no longer available.")
    if not ProductPrice.objects.filter(product=product, country=country).exists():
        raise CartError(f"This item is not sold in {country.name}.")
    if variant.stock == 0:
        raise CartError("Sorry, this size is sold out.")
    item = CartItem.objects.filter(cart=cart, variant=variant).first()
    wanted = (item.quantity if item else 0) + quantity
    if wanted > min(variant.stock, MAX_PER_ITEM):
        have = item.quantity if item else 0
        if have >= variant.stock:
            raise CartError(f"You already have all {variant.stock} in your bag.")
        raise CartError(f"Only {variant.stock} left in this size.")
    if item:
        item.quantity = wanted
        item.save(update_fields=["quantity"])
    else:
        CartItem.objects.create(cart=cart, variant=variant, quantity=wanted)
    cart.save(update_fields=["updated_at"])


def set_quantity(cart, item_id, quantity):
    item = CartItem.objects.select_related("variant").filter(cart=cart, pk=item_id).first()
    if item is None:
        raise CartError("That item is not in your bag.")
    if quantity < 1:
        item.delete()
        return
    if quantity > min(item.variant.stock, MAX_PER_ITEM):
        raise CartError(f"Only {min(item.variant.stock, MAX_PER_ITEM)} available in this size.")
    item.quantity = quantity
    item.save(update_fields=["quantity"])


def remove_item(cart, item_id):
    CartItem.objects.filter(cart=cart, pk=item_id).delete()


def clear(cart):
    CartItem.objects.filter(cart=cart).delete()


def cart_lines(cart):
    """[(Variant, quantity)] for checkout."""
    return [(i.variant, i.quantity) for i in CartItem.objects.filter(cart=cart).select_related("variant__product")]


def cart_payload(cart, country):
    """What the bag drawer and the checkout summary show, priced for `country`."""
    items, subtotal, count = [], 0, 0
    for item in _items(cart, country) if cart else []:
        variant, product = item.variant, item.variant.product
        price_row = product.country_prices[0] if getattr(product, "country_prices", None) else None
        unit = price_row.current if price_row else None
        problem = ""
        if not variant.is_active or product.status != Product.PUBLISHED:
            problem = "No longer available"
        elif unit is None:
            problem = f"Not sold in {country.name}"
        elif variant.stock == 0:
            problem = "Sold out"
        elif item.quantity > variant.stock:
            problem = f"Only {variant.stock} left"
        ok = not problem
        image = product.primary_image
        line_total = (unit or 0) * item.quantity
        if ok:
            subtotal += line_total
        count += item.quantity
        items.append({
            "id": item.pk,
            "variant_id": variant.pk,
            "name": product.name,
            "brand": product.brand.name if product.brand_id else "",
            "size": variant.size_label,
            "color": variant.color,
            "quantity": item.quantity,
            "max": min(variant.stock, MAX_PER_ITEM),
            "unit_price": unit,
            "line_total": line_total,
            "image": image.url(image.best_width(200)) if image else "",
            "placeholder_color": image.placeholder_color if image else "#e8e8ed",
            "url": reverse("catalog:product", args=[country.code_lower, product.slug]),
            "ok": ok,
            "problem": problem,
        })
    threshold = country.free_delivery_threshold
    return {
        "country": country.code_lower,
        "currency": country.currency_code,
        "items": items,
        "count": count,
        "subtotal": subtotal,
        "all_ok": bool(items) and all(i["ok"] for i in items),
        "free_delivery": {"threshold": threshold, "remaining": max(0, threshold - subtotal)} if threshold else None,
    }
