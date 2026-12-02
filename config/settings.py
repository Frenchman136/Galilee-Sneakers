"""Django settings. Everything that changes between your laptop and the live site comes from the .env file."""
import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse_lazy
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# --------------------------------------------------------------------------- core
DEBUG = env_bool("DEBUG", False)

SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key-change-me"
    else:
        raise ImproperlyConfigured("Set SECRET_KEY in your .env file.")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else "")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "unfold",  # must come before django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "rest_framework",
    "storages",
    "core",
    "catalog",
    "inventory",
    "orders",
    "payments",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.CountryMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
            ],
        },
    },
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "Africa/Kampala"  # same offset as Nairobi
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------------- database
DATABASE_URL = env("DATABASE_URL")
USING_TRANSACTION_POOLER = env_bool("DB_TRANSACTION_POOLER", False)

if DATABASE_URL:
    _is_local = any(host in DATABASE_URL for host in ("localhost", "127.0.0.1"))
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=0 if USING_TRANSACTION_POOLER else 60,
            ssl_require=not _is_local,
        )
    }
    if USING_TRANSACTION_POOLER:
        # Required when connecting through a transaction pooler (Supabase port 6543).
        DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --------------------------------------------------------------------------- files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT")) if env("MEDIA_ROOT") else BASE_DIR / "media"  # on the VPS: a folder outside the code

SUPABASE_URL = env("SUPABASE_URL", "").rstrip("/")
SUPABASE_BUCKET = env("SUPABASE_BUCKET", "product-images")
SUPABASE_S3_KEY_ID = env("SUPABASE_S3_KEY_ID", "")
SUPABASE_S3_SECRET = env("SUPABASE_S3_SECRET", "")
SUPABASE_S3_REGION = env("SUPABASE_S3_REGION", "us-east-1")
USE_SUPABASE_STORAGE = bool(SUPABASE_URL and SUPABASE_S3_KEY_ID and SUPABASE_S3_SECRET)

if USE_SUPABASE_STORAGE:
    _host = SUPABASE_URL.split("://", 1)[-1]
    _default_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": SUPABASE_S3_KEY_ID,
            "secret_key": SUPABASE_S3_SECRET,
            "bucket_name": SUPABASE_BUCKET,
            "endpoint_url": f"{SUPABASE_URL}/storage/v1/s3",
            "region_name": SUPABASE_S3_REGION,
            "signature_version": "s3v4",
            "addressing_style": "path",
            # Public bucket: the browser loads photos straight from Supabase, no signed URLs.
            "custom_domain": f"{_host}/storage/v1/object/public/{SUPABASE_BUCKET}",
            "querystring_auth": False,
            "default_acl": None,
            "file_overwrite": True,
            "object_parameters": {"CacheControl": "public, max-age=31536000, immutable"},
        },
    }
else:
    _default_storage = {"BACKEND": "django.core.files.storage.FileSystemStorage"}

STORAGES = {
    "default": _default_storage,
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# --------------------------------------------------------------------------- shop
SHOP_NAME = env("SHOP_NAME", "Galilee Sneakers")
DEFAULT_COUNTRY = env("DEFAULT_COUNTRY", "ug")
ORDER_PREFIX = env("ORDER_PREFIX", "SS")
OWNER_EMAIL = env("OWNER_EMAIL", "galileesneakers@gmail.com")
SITE_URL = env("SITE_URL", "http://localhost:8000").rstrip("/")
LOGIN_REDIRECT_URL = "/"  # replaced below once ADMIN_URL is known
ADMIN_URL = env("ADMIN_URL", "admin/").lstrip("/")
if not ADMIN_URL.endswith("/"):
    ADMIN_URL += "/"

# Photo sizes generated on upload (section 15 of the pseudocode)
IMAGE_WIDTHS = [200, 400, 800, 1200, 1600]
IMAGE_MIN_WIDTH = 800  # smaller photos are refused (the plan said 1200; 800 accepts phone/WhatsApp photos)
IMAGE_MAX_BYTES = 8 * 1024 * 1024
IMAGE_WEBP_QUALITY = 80

PAYMENT_PROVIDER = env("PAYMENT_PROVIDER", "mock")
PAYMENT_WEBHOOK_SECRET = env("PAYMENT_WEBHOOK_SECRET", "dev-webhook-secret")
if not DEBUG and PAYMENT_WEBHOOK_SECRET in ("dev-webhook-secret", "change-me-too", ""):
    raise ImproperlyConfigured("Set PAYMENT_WEBHOOK_SECRET in your .env file to a long random string.")
SMS_BACKEND = "core.sms.ConsoleSMS"

# --------------------------------------------------------------------------- email
if env("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    EMAIL_PORT = int(env("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "orders@example.com")
REPLY_TO_EMAIL = env("REPLY_TO_EMAIL", "")

# --------------------------------------------------------------------------- API
REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "catalog.api.ShopPagination",
    "PAGE_SIZE": 12,
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]
    + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "600/min",
        "stock_alert": "10/hour",
        "track": "20/min",
    },
}

# --------------------------------------------------------------------------- security (live site)
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600
    SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30  # carts survive a month


# --------------------------------------------------------------------------- admin (django-unfold)
def _can(permission):
    return lambda request: request.user.has_perm(permission)

def _static(path):
    def url(request):
        from django.templatetags.static import static

        return static(path)

    return url


UNFOLD = {
    "SITE_TITLE": f"{SHOP_NAME} admin",
    "SITE_HEADER": SHOP_NAME,
    "SITE_SUBHEADER": "Shop manager",
    "SITE_URL": "/",
    "SITE_SYMBOL": "storefront",
        "SITE_FAVICONS": [
        {"rel": "icon", "sizes": "32x32", "type": "image/png", "href": _static("brand/favicon-32.png")},
        {"rel": "icon", "type": "image/svg+xml", "href": _static("brand/icon.svg")},
        {"rel": "apple-touch-icon", "href": _static("brand/apple-touch-icon.png")},
    ],
    "DASHBOARD_CALLBACK": "dashboard.views.dashboard_callback",
    "STYLES": ["/static/admin/galilee.css?v=4"],
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Shop",
                "separator": False,
                "items": [
                    {"title": "Dashboard", "icon": "dashboard", "link": reverse_lazy("admin:index")},
                    {"title": "Sell in shop", "icon": "point_of_sale", "link": reverse_lazy("dashboard:sell"),
                     "permission": _can("orders.view_order")},
                    {"title": "Receive stock", "icon": "move_to_inbox", "link": reverse_lazy("dashboard:receive"),
                     "permission": _can("inventory.add_stockmovement")},
                    {
                        "title": "Orders",
                        "icon": "receipt_long",
                        "link": reverse_lazy("admin:orders_order_changelist"),
                        "permission": _can("orders.view_order"),
                    },
                    {
                        "title": "Shoes",
                        "icon": "checkroom",
                        "link": reverse_lazy("admin:catalog_product_changelist"),
                        "permission": _can("catalog.view_product"),
                    },
                    {
                        "title": "Sizes and stock",
                        "icon": "inventory_2",
                        "link": reverse_lazy("admin:catalog_variant_changelist"),
                        "permission": _can("catalog.view_variant"),
                    },
                    {
                        "title": "Waiting for restock",
                        "icon": "notifications_active",
                        "link": reverse_lazy("admin:inventory_stockalert_changelist"),
                        "permission": _can("inventory.view_stockalert"),
                    },
                    {
                        "title": "Stock history",
                        "icon": "history",
                        "link": reverse_lazy("admin:inventory_stockmovement_changelist"),
                        "permission": _can("inventory.view_stockmovement"),
                    },
                    {"title": "Reports", "icon": "summarize", "link": reverse_lazy("dashboard:reports"),
                     "permission": lambda request: request.user.is_superuser or request.user.groups.filter(name="Owner").exists()},
                    {
                        "title": "Expenses",
                        "icon": "payments",
                        "link": reverse_lazy("admin:core_expense_changelist"),
                        "permission": _can("core.view_expense"),
                    },
                ],
            },
            {
                "title": "Catalog setup",
                "separator": True,
                "items": [
                    {
                        "title": "Categories",
                        "icon": "category",
                        "link": reverse_lazy("admin:catalog_category_changelist"),
                        "permission": _can("catalog.view_category"),
                    },
                    {
                        "title": "Brands",
                        "icon": "sell",
                        "link": reverse_lazy("admin:catalog_brand_changelist"),
                        "permission": _can("catalog.view_brand"),
                    },
                    {
                        "title": "Size charts",
                        "icon": "straighten",
                        "link": reverse_lazy("admin:catalog_sizechart_changelist"),
                        "permission": _can("catalog.view_sizechart"),
                    },
                ],
            },
            {
                "title": "Settings",
                "separator": True,
                "items": [
                    {
                        "title": "Countries",
                        "icon": "public",
                        "link": reverse_lazy("admin:core_country_changelist"),
                        "permission": _can("core.view_country"),
                    },
                    {
                        "title": "Delivery zones",
                        "icon": "local_shipping",
                        "link": reverse_lazy("admin:core_deliveryzone_changelist"),
                        "permission": _can("core.view_deliveryzone"),
                    },
                    {
                        "title": "Site settings",
                        "icon": "tune",
                        "link": reverse_lazy("admin:core_sitesettings_changelist"),
                        "permission": _can("core.view_sitesettings"),
                    },
                    {
                        "title": "Info pages",
                        "icon": "article",
                        "link": reverse_lazy("admin:core_page_changelist"),
                        "permission": _can("core.view_page"),
                    },
                    {
                        "title": "Messages sent",
                        "icon": "sms",
                        "link": reverse_lazy("admin:core_message_changelist"),
                        "permission": _can("core.view_message"),
                    },
                    {
                        "title": "Users",
                        "icon": "person",
                        "link": reverse_lazy("admin:auth_user_changelist"),
                        "permission": _can("auth.view_user"),
                    },
                    {
                        "title": "Roles (groups)",
                        "icon": "group",
                        "link": reverse_lazy("admin:auth_group_changelist"),
                        "permission": _can("auth.view_group"),
                    },
                ],
            },
        ],
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

LOGIN_REDIRECT_URL = f"/{ADMIN_URL}"

# Errors go to the console, which on the VPS means `journalctl -u galilee` shows them.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}
