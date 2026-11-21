"""Product queries shared by the web pages and the API, so both always filter the same way."""
import re

from django.db.models import Case, Exists, F, IntegerField, Max, Min, OuterRef, Prefetch, Q, Subquery, When

from .models import Brand, Category, Product, ProductImage, ProductPrice, Variant

LETTER_ORDER = {"XXS": 0, "XS": 1, "S": 2, "M": 3, "L": 4, "XL": 5, "XXL": 6, "XXXL": 7}
GENDERS = {"men", "women", "unisex", "kids"}


def products_for_country(country):
    """Published products that have a price in `country`, with that price, photos and sizes preloaded.

    Adds: p_price, p_sale (the country's prices) and current_price (sale price if lower).
    """
    price_rows = ProductPrice.objects.filter(product=OuterRef("pk"), country=country)
    return (
        Product.objects.filter(status=Product.PUBLISHED)
        .annotate(p_price=Subquery(price_rows.values("price")[:1]), p_sale=Subquery(price_rows.values("sale_price")[:1]))
        .filter(p_price__isnull=False)
        .annotate(
            current_price=Case(
                When(p_sale__isnull=False, p_sale__lt=F("p_price"), then=F("p_sale")),
                default=F("p_price"),
                output_field=IntegerField(),
            )
        )
        .select_related("brand", "category", "category__parent")
        .prefetch_related(
            Prefetch("images", queryset=ProductImage.objects.order_by("position", "id"), to_attr="gallery"),
            Prefetch("variants", queryset=Variant.objects.filter(is_active=True).order_by("id"), to_attr="active_variants"),
        )
    )


def _values(params, name):
    """Accepts ?size=41&size=42 and ?size=41,42 alike."""
    getlist = getattr(params, "getlist", None)
    raw = getlist(name) if getlist else [params.get(name)] if params.get(name) else []
    out = []
    for item in raw:
        out.extend(part.strip() for part in str(item).split(",") if part.strip())
    return out


def _truthy(value):
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


ORDERINGS = {
    "price": "current_price",
    "-price": "-current_price",
    "newest": "-created_at",
    "-created_at": "-created_at",
    "created_at": "created_at",
    "name": "name",
}


def apply_filters(qs, params):
    """category, brand, gender, size, color, min_price, max_price, on_sale, new, in_stock, search/q, ordering."""
    slug = (params.get("category") or "").strip()
    if slug:
        category = Category.objects.filter(slug=slug, is_active=True).first()
        if category is None:
            return qs.none()
        qs = qs.filter(category_id__in=category.descendant_ids())

    brands = _values(params, "brand")
    if brands:
        qs = qs.filter(brand__slug__in=brands)

    gender = (params.get("gender") or "").lower()
    if gender in GENDERS:
        qs = qs.filter(gender__in=[gender, "unisex"] if gender in {"men", "women"} else [gender])

    sizes, colors = _values(params, "size"), _values(params, "color")
    if sizes or colors:
        # one single variant must satisfy size AND colour AND be in stock
        match = Variant.objects.filter(product=OuterRef("pk"), is_active=True, stock__gt=0)
        if sizes:
            match = match.filter(size__in=sizes)
        if colors:
            q = Q()
            for c in colors:
                q |= Q(color__iexact=c)
            match = match.filter(q)
        qs = qs.filter(Exists(match))
    elif _truthy(params.get("in_stock")):
        qs = qs.filter(Exists(Variant.objects.filter(product=OuterRef("pk"), is_active=True, stock__gt=0)))

    low, high = _int(params.get("min_price")), _int(params.get("max_price"))
    if low is not None:
        qs = qs.filter(current_price__gte=low)
    if high is not None:
        qs = qs.filter(current_price__lte=high)

    if _truthy(params.get("on_sale")):
        qs = qs.filter(p_sale__isnull=False, p_sale__lt=F("p_price"))
    if _truthy(params.get("new")):
        qs = qs.filter(is_new_arrival=True)

    text = (params.get("search") or params.get("q") or "").strip()
    for word in text.split()[:6]:
        qs = qs.filter(
            Q(name__icontains=word)
            | Q(brand__name__icontains=word)
            | Q(description__icontains=word)
            | Q(category__name__icontains=word)
            | Q(category__parent__name__icontains=word)
        )

    order = ORDERINGS.get((params.get("ordering") or params.get("sort") or "").strip(), "-created_at")
    return qs.order_by(order, "-id")


def size_sort_key(size):
    try:
        return (0, float(size), "")
    except ValueError:
        pass
    upper = size.upper()
    if upper in LETTER_ORDER:
        return (1, LETTER_ORDER[upper], "")
    return (2, 0, size)


def shop_facets(base_qs):
    """Filter choices (brands, sizes, colours, price range) that exist in `base_qs`."""
    ids = base_qs.order_by().values("pk")
    brands = list(Brand.objects.filter(products__in=ids).distinct().order_by("name"))
    variants = Variant.objects.filter(product__in=ids, is_active=True, stock__gt=0)
    sizes = sorted({v for v in variants.values_list("size", flat=True)}, key=size_sort_key)
    colors = sorted({c for c in variants.values_list("color", flat=True) if c}, key=str.lower)
    bounds = base_qs.order_by().aggregate(low=Min("current_price"), high=Max("current_price"))
    return {"brands": brands, "sizes": sizes, "colors": colors, "price_low": bounds["low"], "price_high": bounds["high"]}


def nav_categories(country):
    """Top-level categories that have something to show in this country (used by the menu)."""
    used = set(products_for_country(country).order_by().values_list("category_id", flat=True))
    out = []
    for top in Category.objects.filter(is_active=True, parent__isnull=True):
        if used & set(top.descendant_ids()):
            out.append({"name": top.name, "slug": top.slug})
    return out


def natural_slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
