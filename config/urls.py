from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path, register_converter
from django.views.generic import RedirectView

from catalog.sitemaps import ShopSitemap
from core import views as core_views
from core.converters import CountryConverter

register_converter(CountryConverter, "cc")

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    # JSON API (also used by a future mobile app)
    path("api/", include("catalog.api_urls")),
    path("api/", include("orders.api_urls")),
    # Payments: webhooks and the development simulator
    path("payments/", include("payments.urls")),
    # Dashboard CSV exports
    path("dashboard/", include("dashboard.urls")),
    # Order tracking is country independent (links are sent by SMS/email)
    path("", include("orders.urls_global")),
    path("favicon.ico", RedirectView.as_view(url=settings.STATIC_URL + "brand/favicon.ico", permanent=True)),
    path("robots.txt", core_views.robots_txt, name="robots"),
    path("sitemap.xml", sitemap, {"sitemaps": {"shop": ShopSitemap}}, name="sitemap"),
    path("", core_views.root_redirect, name="root"),
    # Everything the customer browses lives under /ug/ or /ke/
    path("<cc:country>/", include("catalog.urls")),
    path("<cc:country>/", include("orders.urls")),
    path("<cc:country>/", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "core.views.not_found"
handler500 = "core.views.server_error"
