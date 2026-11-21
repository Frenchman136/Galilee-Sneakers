from django.http import Http404

from .countries import get_active_countries, guess_country


class CountryMiddleware:
    """Sets request.country: from the /ug/ or /ke/ part of the URL, otherwise a best guess."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.country = None
        request._country_from_url = False
        response = self.get_response(request)
        country = getattr(request, "country", None)
        if (
            getattr(request, "_country_from_url", False)
            and country is not None
            and request.COOKIES.get("country") != country.code_lower
        ):
            response.set_cookie("country", country.code_lower, max_age=60 * 60 * 24 * 365, samesite="Lax")
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        code = view_kwargs.get("country")
        if code is not None:
            country = get_active_countries().get(code)
            if country is None:
                raise Http404("Unknown country")
            request._country_from_url = True
            request.country = country
            view_kwargs["country"] = country  # views receive the Country object, not the 'ug' text
        else:
            request.country = guess_country(request)
        return None
