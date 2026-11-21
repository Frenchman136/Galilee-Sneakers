import io
import shutil
import tempfile

from django.test import override_settings
from PIL import Image

from catalog.models import Category, Product, ProductImage, ProductPrice, Variant
from core.models import Country, DeliveryZone
from inventory.models import StockMovement
from inventory.services import change_stock

_tmp = tempfile.mkdtemp()
temp_media = override_settings(MEDIA_ROOT=_tmp, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})


def cleanup():
    shutil.rmtree(_tmp, ignore_errors=True)


def photo(w=1200, h=1500, color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    buf.seek(0)
    buf.name = "x.jpg"
    return buf


def make_product(name="Test Sneaker", sizes=(("41", 3), ("42", 1)), published=True, ug_price=100000, ke_price=3500, image=False):
    cat, _ = Category.objects.get_or_create(slug="sneakers", defaults={"name": "Sneakers"})
    p = Product.objects.create(name=name, category=cat, status=Product.PUBLISHED if published else Product.DRAFT)
    for code, price in (("UG", ug_price), ("KE", ke_price)):
        if price:
            ProductPrice.objects.create(product=p, country=Country.objects.get(code=code), price=price)
    for size, qty in sizes:
        v = Variant.objects.create(product=p, size=size, color="Black")
        if qty:
            change_stock(v, qty, StockMovement.RESTOCK)
    return p


def make_zone(code="UG", fee=8000, method="rider"):
    return DeliveryZone.objects.create(country=Country.objects.get(code=code), name=f"Zone {code}", method=method, fee=fee)
