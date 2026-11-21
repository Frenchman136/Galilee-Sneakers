"""Fills a fresh database with a believable demo shop using the photos in seed_data/photos.

Run:  python manage.py seed_demo          (add --reset to wipe the demo products first)
Everything here is placeholder: names, prices, stock, sizes, pages and phone numbers. Replace it in the admin.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog import images as imaging
from catalog.models import Brand, Category, Product, ProductImage, ProductPrice, SizeChart, Variant
from core.models import Country, DeliveryZone, Page, SiteSettings
from inventory.models import StockAlert, StockMovement
from inventory.services import change_stock
from orders.models import Order
from orders.services import Line, create_order, set_order_status

PHOTOS = Path(settings.BASE_DIR) / "seed_data" / "photos"

MEN = [str(n) for n in range(39, 46)]
WOMEN = [str(n) for n in range(36, 42)]
STOCK = [3, 5, 7, 7, 5, 3, 2]

# One entry per shoe. "photos" are files in seed_data/photos (the first is the main photo, the second shows on hover;
# with a single photo the hover picture is a zoomed crop of it). Names are neutral descriptions: edit them in the admin.
PRODUCTS = [
    dict(slug="black-retro-runner", name="Black Suede Retro Runner", cat="sneakers", gender="men", color="Black",
         desc="A dark, chunky retro runner in soft suede with reflective piping and a deep cushioned sole. Looks sharp with jeans or joggers.",
         fit="Fits true to size.", photos=["black-retro-runner-1.jpg"], prices={"UG": (260000, None), "KE": (8800, None)},
         sizes=MEN, stock=[2, 4, 6, 6, 4, 3, 1], tags=("hero", "new")),
    dict(slug="silver-blue-gel-runner", name="Silver & Blue Gel Runner", cat="running", gender="men", color="Silver Blue",
         desc="Metallic silver panels, breathable blue mesh and visible gel cushioning. A bold running-style shoe made for all-day wear.",
         fit="True to size. Snug in the heel.", photos=["silver-blue-gel-runner-1.jpg", "silver-blue-gel-runner-2.jpg"],
         prices={"UG": (290000, 245000), "KE": (9800, 8200)}, sizes=MEN, stock=[1, 3, 5, 5, 4, 2, 0], tags=("featured", "new")),
    dict(slug="pink-mocha-cushion-sneaker", name="Pink & Mocha Cushion Sneaker", cat="sneakers", gender="women", color="Mocha Pink",
         desc="Soft mocha and cream leather panels with pink laces and a visible air-cushion heel. Comfortable, colourful and easy to style.",
         fit="Fits true to size.", photos=["pink-mocha-cushion-1.jpg", "pink-mocha-cushion-2.jpg"],
         prices={"UG": (250000, None), "KE": (8500, None)}, sizes=WOMEN, stock=[2, 4, 5, 5, 3, 1], tags=("new",)),
    dict(slug="grey-zip-slip-on", name="Grey Zip Slip-On Sneaker", cat="sneakers", gender="men", color="Grey",
         desc="A slip-on with a front zip, ripstop mesh upper and a thick cushioned sole. Quick to put on and comfortable all day.",
         fit="Roomy toe box. Take your usual size.", photos=["grey-zip-slip-on-1.jpg", "grey-zip-slip-on-2.jpg"],
         prices={"UG": (210000, None), "KE": (7200, None)}, sizes=MEN, stock=STOCK, tags=("new",)),
    dict(slug="grey-trail-runner", name="Grey Trail Runner", cat="trail", gender="men", color="Grey",
         desc="A light trail runner with a breathable knit upper, bold black stripes, a grippy outsole and a protective toe cap.",
         fit="True to size.", photos=["grey-trail-runner-1.jpg", "grey-trail-runner-2.jpg"],
         prices={"UG": (240000, None), "KE": (8200, None)}, sizes=MEN, stock=STOCK, tags=()),
    dict(slug="grey-waterproof-hiker", name="Grey Waterproof Trail Shoe", cat="trail", gender="men", color="Grey",
         desc="A weather-ready trail shoe with a waterproof membrane, knit upper and a thick rugged sole. Made for wet roads and weekend walks.",
         fit="True to size.", photos=["grey-waterproof-hiker-1.jpg", "grey-waterproof-hiker-2.jpg"],
         prices={"UG": (270000, None), "KE": (9200, None)}, sizes=MEN, stock=STOCK, tags=()),
    dict(slug="charcoal-waterproof-hiker", name="Charcoal Waterproof Trail Shoe", cat="trail", gender="men", color="Charcoal",
         desc="The darker take on our waterproof trail shoe: charcoal knit, black overlays and a grippy cushioned outsole.",
         fit="True to size.", photos=["charcoal-waterproof-hiker-1.jpg", "charcoal-waterproof-hiker-2.jpg"],
         prices={"UG": (270000, None), "KE": (9200, None)}, sizes=MEN, stock=[1, 3, 4, 4, 3, 2, 1], tags=()),
    dict(slug="white-storm-runner", name="White Storm Runner", cat="running", gender="men", color="White",
         desc="A clean white running shoe with a black midsole stripe, red accents and a weather-ready upper. Light, springy and easy to wear.",
         fit="True to size.", photos=["white-storm-runner-1.jpg"], prices={"UG": (300000, None), "KE": (10200, None)},
         sizes=MEN, stock=[2, 3, 5, 5, 4, 2, 1], tags=("new",)),
    dict(slug="grey-marathon-trainer", name="Grey Marathon Trainer", cat="running", gender="men", color="Grey",
         desc="A breathable grey trainer with black stripes and a thick white sole for everyday miles.",
         fit="True to size.", photos=["grey-marathon-trainer-1.jpg"], prices={"UG": (190000, None), "KE": (6500, None)},
         sizes=MEN, stock=STOCK, tags=()),
    dict(slug="black-vibram-trail-shoe", name="Black Grip Trail Shoe", cat="trail", gender="men", color="Black",
         desc="An all-black waterproof trail shoe with a deep-lug sole for serious grip. Tough, discreet and ready for rain.",
         fit="True to size.", photos=["black-vibram-trail-1.jpg"], prices={"UG": (280000, None), "KE": (9500, None)},
         sizes=MEN, stock=[2, 3, 5, 5, 3, 2, 1], tags=()),
    dict(slug="black-logo-trail-sneaker", name="Black Quick-Lace Trail Sneaker", cat="trail", gender="men", color="Black",
         desc="A black trail sneaker with a quick-lace toggle, a bold side logo and a chunky grey-and-black sole.",
         fit="True to size.", photos=["black-logo-trail-1.jpg"], prices={"UG": (230000, None), "KE": (7800, None)},
         sizes=MEN, stock=STOCK, tags=()),
    dict(slug="black-ripstop-trainer", name="Black Ripstop Trainer", cat="sneakers", gender="men", color="Black",
         desc="An all-black trainer with a ripstop upper and a sculpted sole. Clean, quiet and goes with everything.",
         fit="True to size.", photos=["black-ripstop-trainer-1.jpg"], prices={"UG": (220000, None), "KE": (7500, None)},
         sizes=MEN, stock=STOCK, tags=()),
]

ZONES = {
    "UG": [("Kampala", "rider", 8000, "Same day"), ("Entebbe & Wakiso", "rider", 12000, "1 day"),
           ("Other towns in Uganda", "courier", 20000, "2-4 days"), ("Pick up in our Kampala shop", "pickup", 0, "Ready in 1 hour")],
    "KE": [("Nairobi", "rider", 350, "1 day"), ("Nairobi outskirts", "rider", 500, "1-2 days"),
           ("Mombasa and other towns", "courier", 800, "2-5 days")],
}

PAGES = {
    "about": ("About us", "We are a Kampala shoe shop bringing everyday shoes to customers across Uganda and Kenya.\n\nThis text is a placeholder: edit it in the admin under Pages."),
    "delivery": ("Delivery", "We deliver by rider inside Kampala and Nairobi and by courier to other towns. Fees and times are shown at checkout.\n\nPlaceholder text: edit it in the admin under Pages."),
    "returns": ("Returns", "Wrong size? Tell us within 7 days and we will help you exchange it. Shoes must be unworn and in the original box.\n\nPlaceholder text: write your real policy in the admin."),
    "privacy": ("Privacy", "Placeholder: write your privacy policy here. We keep the details customers give us (name, phone, delivery address) only to deliver their orders."),
    "terms": ("Terms", "Placeholder: write your terms of sale here."),
}

SIZE_ROWS = [(36, 3, 4, 22.8), (37, 4, 5, 23.5), (38, 5, 6, 24.1), (39, 6, 7, 24.8), (40, 6.5, 7.5, 25.4), (41, 7, 8, 26.1),
             (42, 8, 9, 26.7), (43, 9, 10, 27.4), (44, 10, 11, 28.1), (45, 11, 12, 28.7)]


class Command(BaseCommand):
    help = "Create demo data (products from seed_data/photos, prices in UGX and KES, stock, sample orders)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing products first.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo makes fake data and demo logins, so it only runs when DEBUG=True.")
        if options["reset"]:
            Order.objects.all().delete()
            StockMovement.objects.all().delete()
            StockAlert.objects.all().delete()
            for p in Product.objects.all():
                p.delete()
            Category.objects.filter(parent__isnull=False).delete()
            Brand.objects.all().delete()
        elif Product.objects.exists():
            self.stdout.write("Products already exist. Use --reset to start over.")
            return
        with transaction.atomic():
            self._base()
            for spec in PRODUCTS:
                self._product(spec)
        self._orders()
        call_command("setup_roles", verbosity=0)
        self._users()
        self.stdout.write(self.style.SUCCESS("Demo shop ready. Open http://localhost:8000/ and the admin at /%s" % settings.ADMIN_URL))

    # --------------------------------------------------------------------------------------
    def _base(self):
        site = SiteSettings.load()
        site.shop_name = "Galilee Sneakers"
        site.phone = "+256 741 408191"
        site.email = "galileesneakers@gmail.com"
        site.save()
        shoes, _ = Category.objects.get_or_create(slug="shoes", defaults={"name": "Shoes", "position": 1})
        for i, (slug, name) in enumerate([("sneakers", "Sneakers"), ("running", "Running"), ("trail", "Trail & Hiking")], 1):
            Category.objects.get_or_create(slug=slug, defaults={"name": name, "parent": shoes, "position": i})
        for code, rows in ZONES.items():
            country = Country.objects.get(code=code)
            for i, (name, method, fee, est) in enumerate(rows):
                DeliveryZone.objects.get_or_create(country=country, name=name, defaults=dict(method=method, fee=fee, estimated_days=est, position=i))
        for slug, (title, body) in PAGES.items():
            Page.objects.get_or_create(slug=slug, defaults={"title": title, "body": body})
        if not SizeChart.objects.exists():
            for i, (eu, uk, us, cm) in enumerate(SIZE_ROWS):
                SizeChart.objects.create(eu=str(eu), uk=f"{uk:g}", us=f"{us:g}", foot_length_cm=cm, position=i)

    def _product(self, s):
        product = Product.objects.create(
            name=s["name"], slug=s["slug"], category=Category.objects.get(slug=s["cat"]),
            gender=s["gender"], description=s["desc"], fit_note=s["fit"], status=Product.DRAFT,
            is_new_arrival="new" in s["tags"], is_featured="featured" in s["tags"], is_hero="hero" in s["tags"],
        )
        for code, (price, sale) in s["prices"].items():
            step = 1000 if code == "UG" else 100
            cost = round(price * 0.65 / step) * step  # demo: the shop paid about 65% of the full price
            ProductPrice.objects.create(product=product, country=Country.objects.get(code=code), price=price,
                                        sale_price=sale, cost=cost)
        photos = []
        for name in s["photos"]:
            with open(PHOTOS / name, "rb") as fh:
                photos.append(imaging.limit_source(imaging.open_upload(fh)))
        alt = product.name
        ProductImage.create_from_upload(product, photos[0], is_primary=True, position=1, alt_text=alt, focus_x=50, focus_y=56, zoom=100, color=s["color"])
        if len(photos) > 1:
            ProductImage.create_from_upload(product, photos[1], is_hover=True, position=2, alt_text=alt + ", another angle", focus_x=50, focus_y=56, zoom=100)
        else:  # a single photo: the hover picture is a close-up of the same shoe
            ProductImage.create_from_upload(product, photos[0], is_hover=True, position=2, alt_text=alt + ", close-up", focus_x=58, focus_y=62, zoom=170)
        for size, qty in zip(s["sizes"], s["stock"]):
            v = Variant.objects.create(product=product, size=size, size_system=Variant.EU, color=s["color"])
            if qty:
                change_stock(v, qty, StockMovement.RESTOCK, note="Demo stock")
        product.status = Product.PUBLISHED
        product.save()

    def _orders(self):
        if Order.objects.exists():
            return
        uganda, kenya = Country.objects.get(code="UG"), Country.objects.get(code="KE")
        variant = lambda slug, size: Variant.objects.get(product__slug=slug, size=size)
        samples = [
            (uganda, "Aisha Namukasa", "0772123456", "cash_on_delivery", "Kampala", [("black-retro-runner", "41", 1)], ["confirmed", "packed", "out_for_delivery", "delivered"]),
            (uganda, "Brian Okello", "0701234567", "cash_on_delivery", "Entebbe & Wakiso", [("grey-zip-slip-on", "42", 1), ("silver-blue-gel-runner", "43", 1)], ["confirmed", "packed"]),
            (kenya, "Grace Wanjiru", "0712345678", "cash_on_delivery", "Nairobi", [("pink-mocha-cushion-sneaker", "38", 1)], ["confirmed", "packed", "out_for_delivery"]),
            (kenya, "Kevin Otieno", "0722345678", "cash_on_delivery", "Nairobi outskirts", [("white-storm-runner", "42", 1)], []),
        ]
        for country, name, phone, method, zone, items, flow in samples:
            order = create_order(
                country=country, lines=[Line(variant(s, z), q) for s, z, q in items], customer_name=name,
                phone=country.normalize_phone(phone), payment_method=method,
                zone=DeliveryZone.objects.get(country=country, name=zone), address="Near the main market (demo address)",
            )
            for status in flow:
                set_order_status(order, status, note="Demo")
        self._history(uganda)

    def _history(self, uganda):
        """Spread some shop (walk-in) sales and expenses over the last 30 days so the dashboard has something to draw."""
        import random
        from datetime import timedelta

        from django.utils import timezone

        from core.models import Expense
        from orders.services import record_walk_in_sale

        rng = random.Random(7)
        slugs = ["black-retro-runner", "grey-trail-runner", "grey-marathon-trainer", "black-ripstop-trainer", "grey-zip-slip-on"]
        for day in range(29, 0, -2):
            for _ in range(rng.choice([1, 1, 2])):
                v = Variant.objects.filter(product__slug=rng.choice(slugs), stock__gt=1).first()
                if not v:
                    continue
                order = record_walk_in_sale(country=uganda, lines=[Line(v, 1)], payment_method="cash")
                Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(days=day, hours=rng.randint(0, 8)))
        today = timezone.localdate()
        for days_ago, cat, amount, note in [(28, "rent", 600000, "Shop rent"), (20, "transport", 80000, "Stock transport"),
                                            (14, "ads", 120000, "Instagram ads"), (9, "rider", 45000, "Rider fees"),
                                            (3, "packaging", 35000, "Shoe boxes and bags")]:
            Expense.objects.create(country=uganda, date=today - timedelta(days=days_ago), category=cat, amount=amount, note=note)

    def _users(self):
        User = get_user_model()
        for username, password, groups, superuser in (("owner", "owner12345", "Owner", True), ("staff", "staff12345", "Staff", False), ("assistant", "assistant12345", "Shop assistant", False)):
            if User.objects.filter(username=username).exists():
                continue
            user = User.objects.create_user(username, f"{username}@example.com", password, is_staff=True, is_superuser=superuser)
            user.groups.add(__import__("django.contrib.auth.models", fromlist=["Group"]).Group.objects.get(name=groups))
        self.stdout.write("Demo logins: owner / owner12345 (everything), staff / staff12345 (orders, stock, products), assistant / assistant12345 (sell in shop only). Change them before going live.")
