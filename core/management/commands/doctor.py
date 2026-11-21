"""`python manage.py doctor`: checks that the shop is set up properly and says what to fix, in plain words."""
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class Command(BaseCommand):
    help = "Check the database, photos, settings and data, and say what needs fixing."

    def handle(self, *args, **options):
        self.problems = 0
        self.warnings = 0
        self.stdout.write(f"Galilee Sneakers setup check ({'development' if settings.DEBUG else 'PRODUCTION'} mode)\n")
        self._database()
        self._storage()
        self._files()
        self._data()
        self._settings()
        self.stdout.write("")
        if self.problems:
            self.stdout.write(self.style.ERROR(f"{self.problems} problem(s) to fix, {self.warnings} warning(s)."))
        elif self.warnings:
            self.stdout.write(self.style.WARNING(f"Works, but {self.warnings} thing(s) to look at."))
        else:
            self.stdout.write(self.style.SUCCESS("Everything looks good."))
        if self.problems:
            raise SystemExit(1)

    # ------------------------------------------------------------------
    def ok(self, text):
        self.stdout.write(self.style.SUCCESS("  OK    ") + text)

    def warn(self, text):
        self.warnings += 1
        self.stdout.write(self.style.WARNING("  WARN  ") + text)

    def fail(self, text):
        self.problems += 1
        self.stdout.write(self.style.ERROR("  FIX   ") + text)

    # ------------------------------------------------------------------
    def _database(self):
        engine = connection.vendor
        try:
            connection.ensure_connection()
        except Exception as exc:  # noqa: BLE001
            self.fail(f"Cannot reach the database ({exc}). Check DATABASE_URL in .env.")
            return
        self.ok(f"Database connected ({engine})")
        if engine == "sqlite" and not settings.DEBUG:
            self.fail("Production is using SQLite. Set DATABASE_URL to your PostgreSQL database.")
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if pending:
            self.fail(f"{len(pending)} database update(s) not applied. Run: python manage.py migrate")
        else:
            self.ok("Database is up to date")

    def _storage(self):
        name = f"doctor-{uuid.uuid4().hex}.txt"
        try:
            saved = default_storage.save(name, ContentFile(b"ok"))
            good = default_storage.exists(saved)
            default_storage.delete(saved)
        except Exception as exc:  # noqa: BLE001
            self.fail(f"Cannot save photos ({exc}). Check that {settings.MEDIA_ROOT} exists and the server user can write to it.")
            return
        if good:
            where = "Supabase Storage" if settings.USE_SUPABASE_STORAGE else str(settings.MEDIA_ROOT)
            self.ok(f"Photos can be saved ({where})")
        else:
            self.fail("A test file was saved but could not be found again.")
        from PIL import features

        if features.check("webp"):
            self.ok("Image tools can make WebP photos")
        else:
            self.fail("Pillow has no WebP support, so uploads will fail. Reinstall: pip install --force-reinstall Pillow")

    def _files(self):
        for rel, why in (("css/site.css", "the shop's styling"), ("js/app.js", "the shop's scripts"),
                         ("js/vendor/motion.js", "animations"), ("admin/chart.umd.js", "the dashboard graphs")):
            if (settings.BASE_DIR / "static" / rel).exists():
                self.ok(f"Found {rel}")
            else:
                self.fail(f"Missing static/{rel} ({why}).")
        if not settings.DEBUG and not (settings.STATIC_ROOT and settings.STATIC_ROOT.exists()):
            self.fail("Static files not collected. Run: python manage.py collectstatic --noinput")

    def _data(self):
        from catalog.models import Product, ProductPrice
        from core.models import Country, DeliveryZone, SiteSettings

        countries = Country.objects.filter(is_active=True)
        if countries.exists():
            self.ok("Countries: " + ", ".join(c.name for c in countries))
        else:
            self.fail("No active country. Open the admin > Countries.")
        for c in countries:
            if not DeliveryZone.objects.filter(country=c, is_active=True).exists():
                self.warn(f"{c.name} has no delivery area, so customers there cannot check out (admin > Delivery zones).")
            if c.whatsapp_number in ("", "256000000000", "254000000000"):
                self.warn(f"{c.name} has no real WhatsApp number (admin > Countries).")
        site = SiteSettings.load()
        if "Sole" in site.shop_name:
            self.warn("Shop name still says Sole & Stride (admin > Site settings).")
        live = Product.objects.filter(status=Product.PUBLISHED).count()
        if live:
            self.ok(f"{live} product(s) live")
        else:
            self.warn("No published products yet.")
        no_cost = ProductPrice.objects.filter(product__status=Product.PUBLISHED, cost=0).count()
        if no_cost:
            self.warn(f"{no_cost} live price(s) have no cost entered, so profit can't be worked out for them.")
        User = get_user_model()
        if User.objects.filter(is_superuser=True, is_active=True).exists():
            self.ok("An owner login exists")
        else:
            self.fail("No owner login. Run: python manage.py createsuperuser")
        if not settings.DEBUG and User.objects.filter(username__in=["owner", "staff", "assistant"], is_active=True).exists():
            self.fail("Demo logins (owner, staff, assistant) still exist. Delete them or change their passwords.")

    def _settings(self):
        if settings.DEBUG:
            self.warn("DEBUG is on. That's right for your own computer and WRONG for the live site.")
            return
        self.ok("DEBUG is off")
        if "dev-only" in settings.SECRET_KEY or "change-me" in settings.SECRET_KEY:
            self.fail("SECRET_KEY is a placeholder. Generate a long random one.")
        if not settings.SITE_URL.startswith("https://"):
            self.warn(f"SITE_URL is {settings.SITE_URL}. Use your https:// address so links in SMS and email work.")
        if not settings.ALLOWED_HOSTS or "*" in settings.ALLOWED_HOSTS:
            self.fail("ALLOWED_HOSTS must list your domain name.")
        if settings.ADMIN_URL == "admin/":
            self.warn("The admin is at /admin/. Change ADMIN_URL to something less obvious.")
        if not settings.EMAIL_HOST:
            self.warn("Email is not set up, so emails are not sent (EMAIL_* in .env).")
        if settings.PAYMENT_PROVIDER == "mock":
            self.warn("Payments are the pretend (mock) kind: the shop takes cash on delivery only until a real provider is connected.")
