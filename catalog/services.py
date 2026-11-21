from .models import Product, ProductPrice


def can_publish(product):
    """Return a list of problems. An empty list means the product may go live."""
    errors = []
    if not product.prices.filter(price__gt=0, country__is_active=True).exists():
        errors.append("Add a price for at least one country.")
    if not product.images.exists():
        errors.append("Add a main photo.")
    variants = product.variants.filter(is_active=True)
    if not variants.exists():
        errors.append("Add at least one size.")
    elif not variants.filter(stock__gt=0).exists():
        errors.append("Add stock to at least one size.")
    return errors


def publish(product):
    """Publish if allowed. Returns (ok, errors)."""
    errors = can_publish(product)
    if errors:
        return False, errors
    product.status = Product.PUBLISHED
    product.save(update_fields=["status", "updated_at"])
    return True, []


def price_for(product, country):
    """The ProductPrice row for this country, or None."""
    return ProductPrice.objects.filter(product=product, country=country).first()


def current_price(product, country):
    row = price_for(product, country)
    return row.current if row else None
