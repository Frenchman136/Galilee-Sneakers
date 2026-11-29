from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from core.countries import get_active_countries

from .models import Product


class ShopSitemap(Sitemap):
    changefreq = "weekly"
    protocol = "http" if settings.DEBUG else "https"

    def items(self):
        out = []
        for cc, country in get_active_countries().items():
            out.append(reverse("catalog:home", args=[cc]))
            out.append(reverse("catalog:shop", args=[cc]))
            from .selectors import products_for_country

            for slug in products_for_country(country).values_list("slug", flat=True):
                out.append(reverse("catalog:product", args=[cc, slug]))
        return out

    def location(self, item):
        return item
