from django.conf import settings
from django.http import HttpResponse, HttpResponseServerError
from django.shortcuts import get_object_or_404, redirect, render
from django.template import loader
from django.urls import reverse
from django.views.decorators.http import require_GET

from .countries import guess_country
from .models import Page


def root_redirect(request):
    country = guess_country(request)
    return redirect(reverse("catalog:home", args=[country.code_lower]))


def page_detail(request, country, slug):
    page = get_object_or_404(Page, slug=slug, is_published=True)
    return render(request, "pages/page.html", {"page": page})


@require_GET
def robots_txt(request):
    lines = [
        "User-agent: *",
        f"Disallow: /{settings.ADMIN_URL}",
        "Disallow: /api/",
        "Disallow: /track/",
        "Disallow: /payments/",
        "Disallow: /dashboard/",
        "",
        f"Sitemap: {settings.SITE_URL}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def not_found(request, exception=None):
    return render(request, "404.html", status=404)


def server_error(request):
    # No context processors here: if the database is the problem, they would fail again.
    return HttpResponseServerError(loader.get_template("500.html").render())
