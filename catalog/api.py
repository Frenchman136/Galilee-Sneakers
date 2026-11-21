"""The shop's own JSON API. The website and (later) a mobile app both read from here.

  GET  /api/countries/                         countries, currencies, payment methods, delivery zones
  GET  /api/categories/?country=ug             category tree (only categories that have products there)
  GET  /api/brands/?country=ug
  GET  /api/products/?country=ug&category=sneakers&size=42&sort=price&page=2
  GET  /api/products/<slug>/?country=ug
  GET  /api/products/<slug>/related/?country=ug
  POST /api/stock-alerts/                      {variant_id, contact, country}

Prices are whole numbers in the country's currency. Exact stock counts are never exposed:
only in_stock / low_stock flags.
"""
from django.conf import settings
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.countries import get_active_countries, guess_country
from core.models import DeliveryZone, PAYMENT_METHOD_LABELS
from inventory.models import StockAlert

from . import selectors
from .colors import color_hex
from .models import Brand, Category, Product, Variant

CARD_WIDTHS = (400, 800)


class ShopPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 48

    def get_paginated_response(self, data):
        return Response({
            "count": self.page.paginator.count,
            "page": self.page.number,
            "pages": self.page.paginator.num_pages,
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": data,
        })


def request_country(request):
    code = (request.query_params.get("country") or "").lower()
    countries = get_active_countries()
    if code:
        if code not in countries:
            raise Http404("Unknown country")
        return countries[code]
    country = guess_country(request)
    if country is None:
        raise Http404("No countries set up")
    return country


# ---------------------------------------------------------------------------------- serializers
def image_json(image):
    if image is None:
        return None
    widths = sorted(image.widths or [])
    return {
        "id": image.pk,
        "alt": image.alt_text,
        "color": image.color,
        "placeholder_color": image.placeholder_color,
        "is_dark": image.is_dark,
        "is_primary": image.is_primary,
        "urls": {str(w): image.url(w) for w in widths},
        "srcset": image.srcset(widths) if widths else "",
    }


def price_json(product, country):
    price, sale = getattr(product, "p_price", None), getattr(product, "p_sale", None)
    on_sale = sale is not None and price is not None and sale < price
    return {
        "currency": country.currency_code,
        "amount": price,
        "sale_amount": sale if on_sale else None,
        "current": sale if on_sale else price,
        "on_sale": on_sale,
    }


def product_card_json(product, country):
    return {
        "id": product.pk,
        "slug": product.slug,
        "name": product.name,
        "brand": product.brand.name if product.brand_id else None,
        "category": product.category.name,
        "gender": product.gender,
        "price": price_json(product, country),
        "image": image_json(product.primary_image),
        "hover_image": image_json(product.hover_image),
        "is_new": product.is_new_arrival,
        "sold_out": product.is_sold_out,
        "colors": sorted({v.color for v in product.variants_active if v.color}),
    }


def variant_json(variant):
    return {
        "id": variant.pk,
        "sku": variant.sku,
        "size": variant.size,
        "size_system": variant.size_system,
        "size_label": variant.size_label,
        "color": variant.color,
        "color_hex": color_hex(variant.color),
        "in_stock": variant.stock > 0,
        "low_stock": variant.is_low,
    }


def product_detail_json(product, country):
    data = product_card_json(product, country)
    variants = sorted(product.variants_active, key=lambda v: (v.color, selectors.size_sort_key(v.size)))
    data.update({
        "description": product.description,
        "fit_note": product.fit_note,
        "attributes": product.attributes or {},
        "category_slug": product.category.slug,
        "images": [image_json(i) for i in product.gallery_images],
        "variants": [variant_json(v) for v in variants],
    })
    return data


def category_tree(country):
    used = set(selectors.products_for_country(country).order_by().values_list("category_id", flat=True))
    out = []
    for top in Category.objects.filter(is_active=True, parent__isnull=True):
        ids = set(top.descendant_ids())
        if not used & ids:
            continue
        children = [
            {"name": c.name, "slug": c.slug}
            for c in Category.objects.filter(parent=top, is_active=True)
            if used & set(c.descendant_ids())
        ]
        out.append({"name": top.name, "slug": top.slug, "children": children})
    return out


# ---------------------------------------------------------------------------------- views
class CountryListView(APIView):
    def get(self, request):
        data = []
        for country in get_active_countries().values():
            zones = DeliveryZone.objects.filter(country=country, is_active=True)
            data.append({
                "code": country.code_lower,
                "name": country.name,
                "currency": country.currency_code,
                "phone_prefix": country.phone_prefix,
                "payment_methods": [{"key": k, "label": PAYMENT_METHOD_LABELS[k]} for k in country.payment_method_keys],
                "free_delivery_threshold": country.free_delivery_threshold or None,
                "delivery_zones": [
                    {"id": z.pk, "name": z.name, "method": z.method, "fee": z.fee, "estimated_days": z.estimated_days}
                    for z in zones
                ],
            })
        return Response(data)


class CategoryListView(APIView):
    def get(self, request):
        return Response(category_tree(request_country(request)))


class BrandListView(APIView):
    def get(self, request):
        country = request_country(request)
        ids = selectors.products_for_country(country).order_by().values("pk")
        brands = Brand.objects.filter(products__in=ids).distinct().order_by("name")
        return Response([{"name": b.name, "slug": b.slug} for b in brands])


class ProductListView(APIView):
    def get(self, request):
        country = request_country(request)
        qs = selectors.apply_filters(selectors.products_for_country(country), request.query_params)
        paginator = ShopPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([product_card_json(p, country) for p in page])


class ProductDetailView(APIView):
    def get(self, request, slug):
        country = request_country(request)
        product = get_object_or_404(selectors.products_for_country(country), slug=slug)
        return Response(product_detail_json(product, country))


class RelatedProductsView(APIView):
    def get(self, request, slug):
        country = request_country(request)
        product = get_object_or_404(selectors.products_for_country(country), slug=slug)
        related = (
            selectors.products_for_country(country)
            .filter(category_id__in=product.category.root.descendant_ids())
            .exclude(pk=product.pk)
            .order_by("-created_at")[:8]
        )
        return Response([product_card_json(p, country) for p in related])


class StockAlertView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stock_alert"

    def post(self, request):
        country = request_country(request) if request.data.get("country") is None else None
        code = str(request.data.get("country") or "").lower()
        if country is None:
            country = get_active_countries().get(code)
        contact = str(request.data.get("contact") or "").strip()
        try:
            variant = Variant.objects.select_related("product").get(
                pk=int(request.data.get("variant_id")), is_active=True, product__status=Product.PUBLISHED
            )
        except (TypeError, ValueError, Variant.DoesNotExist):
            return Response({"error": "That size was not found."}, status=404)
        if country is None:
            return Response({"error": "Unknown country."}, status=400)
        if "@" in contact and "." in contact.split("@")[-1] and len(contact) <= 120:
            pass
        else:
            normalized = country.normalize_phone(contact)
            if not normalized:
                return Response({"error": "Enter a valid phone number or email."}, status=400)
            contact = normalized
        if variant.stock > 0:
            return Response({"error": "Good news, this size is in stock right now."}, status=400)
        try:
            StockAlert.objects.create(variant=variant, contact=contact, country=country)
        except IntegrityError:
            pass  # asked already: same friendly answer
        return Response({"ok": True, "message": "We'll let you know when it's back."}, status=201)
