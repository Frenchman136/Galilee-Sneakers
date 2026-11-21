import json

from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.models import DeliveryZone, SiteSettings

from . import selectors
from .models import Category, Product, SizeChart


def _first_page(qs, params, size=12):
    items = list(qs[: size + 1])
    return items[:size], len(items) > size


def home(request, country):
    base = selectors.products_for_country(country)
    in_stock = base
    hero = base.filter(is_hero=True).first() or base.first()
    featured = base.filter(is_featured=True).exclude(pk=hero.pk if hero else None).first()
    new_arrivals = list(base.filter(is_new_arrival=True).order_by("-created_at")[:8])
    if len(new_arrivals) < 4:
        new_arrivals = list(base.order_by("-created_at")[:8])
    categories = []
    kids = list(Category.objects.filter(is_active=True, parent__isnull=False).order_by("position", "id"))
    for cat in kids or list(Category.objects.filter(is_active=True, parent__isnull=True)):
        qs = base.filter(category_id__in=cat.descendant_ids()).order_by("-is_featured", "-created_at")
        first = qs.first()
        if first:
            categories.append({"category": cat, "image": first.primary_image, "count": qs.count()})
    brands = list(
        base.exclude(brand__isnull=True).order_by().values_list("brand__name", flat=True).distinct()
    )
    zones = DeliveryZone.objects.filter(country=country, is_active=True)
    ctx = {
        "hero": hero,
        "featured": featured,
        "new_arrivals": new_arrivals,
        "home_categories": categories,
        "brand_names": sorted(set(brands)),
        "zones": zones,
        "in_stock": in_stock,
    }
    return render(request, "pages/home.html", ctx)


SORT_CHOICES = [("newest", "Newest"), ("price", "Price: low to high"), ("-price", "Price: high to low")]


def shop(request, country, category=None):
    params = request.GET.copy()
    current_category = None
    if category:
        current_category = get_object_or_404(Category, slug=category, is_active=True)
        params["category"] = category
    base = selectors.products_for_country(country)
    scope = base
    if current_category:
        scope = base.filter(category_id__in=current_category.descendant_ids())
    qs = selectors.apply_filters(base, params)
    page_size = 12
    try:
        page = max(1, int(params.get("page", 1)))
    except ValueError:
        page = 1
    window = list(qs[(page - 1) * page_size : page * page_size + 1])
    products, has_more = window[:page_size], len(window) > page_size
    clear_url = request.path
    if request.GET.get("partial"):
        resp = render(request, "pages/shop_grid.html", {"products": products, "clear_url": clear_url})
        resp["X-Has-More"] = "1" if has_more else "0"
        resp["X-Total"] = str(qs.count())
        return resp
    subcategories = []
    if current_category:
        subcategories = list(Category.objects.filter(parent=current_category, is_active=True))
    ctx = {
        "products": products,
        "total": qs.count(),
        "has_more": has_more,
        "category_obj": current_category,
        "subcategories": subcategories,
        "facets": selectors.shop_facets(scope),
        "params": params,
        "selected": {
            "brand": selectors._values(params, "brand"),
            "size": selectors._values(params, "size"),
            "color": selectors._values(params, "color"),
        },
        "sort": params.get("sort") or "newest",
        "sort_choices": SORT_CHOICES,
        "query": params.get("q") or "",
        "gender": params.get("gender", ""),
        "clear_url": clear_url,
    }
    return render(request, "pages/shop.html", ctx)


def search(request, country):
    q = (request.GET.get("q") or "").strip()
    target = reverse("catalog:shop", args=[country.code_lower])
    return redirect(f"{target}?q={q}" if q else target)


def product_detail(request, country, slug):
    product = get_object_or_404(selectors.products_for_country(country), slug=slug)
    variants = sorted(product.variants_active, key=lambda v: (v.color, selectors.size_sort_key(v.size)))
    colors = []
    for v in variants:
        if v.color and v.color not in colors:
            colors.append(v.color)
    related = list(
        selectors.products_for_country(country)
        .filter(category_id__in=product.category.root.descendant_ids())
        .exclude(pk=product.pk)
        .order_by("-created_at")[:8]
    )
    chart = SizeChart.objects.filter(category__isnull=True) | SizeChart.objects.filter(category=product.category)
    zones = DeliveryZone.objects.filter(country=country, is_active=True)
    price = product.p_sale if product.is_on_sale else product.p_price
    images = product.gallery_images
    jsonld = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.name,
        "description": product.description[:300],
        "sku": variants[0].sku if variants else "",
        "brand": {"@type": "Brand", "name": product.brand.name} if product.brand_id else None,
        "image": [i.url(i.best_width(1200)) for i in images[:4]],
        "offers": {
            "@type": "Offer",
            "priceCurrency": country.currency_code,
            "price": price,
            "availability": "https://schema.org/OutOfStock" if product.is_sold_out else "https://schema.org/InStock",
            "url": f"{settings.SITE_URL}{request.path}",
        },
    }
    jsonld = {k: v for k, v in jsonld.items() if v is not None}
    ctx = {
        "product": product,
        "variants": variants,
        "colors": colors,
        "images": images,
        "related": related,
        "size_chart": chart.distinct().order_by("position", "id"),
        "zones": zones,
        "jsonld": json.dumps(jsonld),
        "variants_json": [
            {"id": v.pk, "size": v.size_label, "color": v.color, "in_stock": v.stock > 0, "low": v.is_low}
            for v in variants
        ],
        "price": price,
    }
    return render(request, "pages/product.html", ctx)
