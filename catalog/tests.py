from django.core.exceptions import ValidationError
from django.test import TestCase
from PIL import Image

from catalog import images as imaging
from catalog import services
from catalog.models import Product, ProductImage, Variant
from core.testutils import cleanup, make_product, photo, temp_media
from inventory.models import StockMovement
from inventory.services import InsufficientStock, change_stock


class StockRules(TestCase):
    def test_stock_cannot_go_negative(self):
        v = make_product().variants.get(size="42")
        with self.assertRaises(InsufficientStock):
            change_stock(v, -2, StockMovement.CORRECTION)
        v.refresh_from_db()
        self.assertEqual(v.stock, 1)

    def test_every_change_is_logged(self):
        v = make_product().variants.get(size="41")
        change_stock(v, -2, StockMovement.WALK_IN_SALE)
        last = StockMovement.objects.filter(variant=v).first()
        self.assertEqual((last.change, last.stock_after), (-2, 1))


@temp_media
class PublishRules(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cleanup()

    def test_cannot_publish_without_photo(self):
        p = make_product(published=False)
        ok, problems = services.publish(p)
        self.assertFalse(ok)
        self.assertTrue(any("photo" in x.lower() for x in problems))

    def test_publish_with_photo_price_and_size(self):
        p = make_product(published=False)
        ProductImage.create_from_upload(p, imaging.open_upload(photo()), is_primary=True)
        ok, _ = services.publish(p)
        self.assertTrue(ok)
        p.refresh_from_db()
        self.assertEqual(p.status, Product.PUBLISHED)


@temp_media
class ImagePipeline(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cleanup()

    def test_rejects_small_photos(self):
        with self.assertRaises(ValidationError):
            imaging.open_upload(photo(300, 300))

    def test_makes_square_webp_sizes_without_upscaling(self):
        p = make_product()
        img = ProductImage.create_from_upload(p, imaging.open_upload(photo(900, 1400)), is_primary=True)
        self.assertEqual(sorted(img.widths), [200, 400, 800])  # 900px source: no 1200/1600
        self.assertRegex(img.base_path, r"^sneakers/test-sneaker/test-sneaker-main-\d\d$")
        from django.core.files.storage import default_storage
        with default_storage.open(img.path(400), "rb") as fh:
            out = Image.open(fh)
            self.assertEqual((out.size, out.format), ((400, 400), "WEBP"))
        self.assertRegex(img.placeholder_color, r"^#[0-9a-f]{6}$")


class CountryHelpers(TestCase):
    def test_phone_normalization(self):
        from core.models import Country
        ug, ke = Country.objects.get(code="UG"), Country.objects.get(code="KE")
        self.assertEqual(ug.normalize_phone("0772 123 456"), "+256772123456")
        self.assertEqual(ug.normalize_phone("+256 772123456"), "+256772123456")
        self.assertEqual(ke.normalize_phone("0712345678"), "+254712345678")
        self.assertEqual(ke.normalize_phone("0112345678"), "+254112345678")
        self.assertIsNone(ug.normalize_phone("12345"))
        self.assertIsNone(ke.normalize_phone("abc"))


class PublicApi(TestCase):
    def test_only_published_and_priced_products_in_country(self):
        make_product("Live")
        make_product("Hidden draft", published=False)
        make_product("UG only", ke_price=None)
        ug = self.client.get("/api/products/?country=ug").json()
        ke = self.client.get("/api/products/?country=ke").json()
        self.assertEqual({r["name"] for r in ug["results"]}, {"Live", "UG only"})
        self.assertEqual({r["name"] for r in ke["results"]}, {"Live"})

    def test_size_filter_and_no_stock_numbers(self):
        p = make_product(sizes=(("41", 3), ("42", 0)))
        r = self.client.get("/api/products/?country=ug&size=42").json()
        self.assertEqual(r["count"], 0)  # size 42 is sold out
        r = self.client.get("/api/products/?country=ug&size=41").json()
        self.assertEqual(r["count"], 1)
        detail = self.client.get(f"/api/products/{p.slug}/?country=ug").json()
        for v in detail["variants"]:
            self.assertNotIn("stock", v)
        self.assertEqual({v["size"]: v["in_stock"] for v in detail["variants"]}, {"41": True, "42": False})

    def test_draft_product_page_is_404(self):
        p = make_product(published=False)
        self.assertEqual(self.client.get(f"/ug/product/{p.slug}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/products/{p.slug}/?country=ug").status_code, 404)

    def test_storefront_pages_load(self):
        make_product()
        for url in ("/ug/", "/ke/", "/ug/shop/", "/ug/shop/?q=test", "/ug/bag/", "/track/", "/sitemap.xml", "/robots.txt"):
            self.assertEqual(self.client.get(url, follow=True).status_code, 200, url)
        self.assertEqual(self.client.get("/xx/").status_code, 404)
