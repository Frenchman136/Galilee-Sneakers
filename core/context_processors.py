from django.conf import settings
from django.core.cache import cache

from .countries import get_active_countries
from .models import SiteSettings


def site(request):
    match = getattr(request, "resolver_match", None)
    if match is not None and match.namespaces and match.namespaces[0] == "admin":
        return {}
    country = getattr(request, "country", None)
    cc = country.code_lower if country else settings.DEFAULT_COUNTRY
    nav = []
    if country is not None:
        from catalog.selectors import nav_categories

        key = f"nav_categories_{cc}"
        nav = cache.get(key)
        if nav is None:
            nav = list(nav_categories(country))
            cache.set(key, nav, 120)
    return {
        "site": SiteSettings.load(),
        "country_obj": country,
        "cc": cc,
        "currency": country.currency_code if country else "",
        "countries": list(get_active_countries().values()),
        "nav_categories": nav,
        "whatsapp_number": country.whatsapp_number if country else "",
        "SITE_URL": settings.SITE_URL,
    }
