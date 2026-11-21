import re

from django.conf import settings
from django.core.cache import cache


def get_active_countries():
    """{'ug': <Country>, 'ke': <Country>} - cached for two minutes."""
    data = cache.get("active_countries")
    if data is None:
        from core.models import Country

        data = {c.code_lower: c for c in Country.objects.filter(is_active=True)}
        cache.set("active_countries", data, 120)
    return data


def guess_country(request):
    """?country=  ->  cookie  ->  browser language region (en-KE)  ->  default."""
    countries = get_active_countries()
    if not countries:
        return None
    code = (request.GET.get("country") or "").lower()
    if code in countries:
        return countries[code]
    code = request.COOKIES.get("country", "").lower()
    if code in countries:
        return countries[code]
    for region in re.findall(r"-([A-Za-z]{2})\b", request.META.get("HTTP_ACCEPT_LANGUAGE", "")):
        if region.lower() in countries:
            return countries[region.lower()]
    default = countries.get(settings.DEFAULT_COUNTRY.lower())
    return default or next(iter(countries.values()))
