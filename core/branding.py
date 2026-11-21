"""Logo and stamp for receipts and reports: the owner's upload if there is one, otherwise the built-in ones."""
from django.conf import settings
from django.templatetags.static import static

from .models import SiteSettings


def _read(field, fallback):
    if field:
        try:
            with field.open("rb") as fh:
                return fh.read()
        except OSError:
            pass
    return (settings.BASE_DIR / "static" / "brand" / fallback).read_bytes()


def logo_bytes():
    return _read(SiteSettings.load().logo, "logo.png")


def stamp_bytes():
    return _read(SiteSettings.load().stamp, "stamp.png")


def logo_url():
    site = SiteSettings.load()
    return site.logo.url if site.logo else static("brand/logo.png")


def stamp_url():
    site = SiteSettings.load()
    return site.stamp.url if site.stamp else static("brand/stamp.png")
