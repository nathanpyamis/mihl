import base64
import hashlib
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "pages",
    "accounts",
    "applications",
    "investors",
    "careers",
    "feed",
    "reports",
    "shares",
    "control",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# SQLite keeps the project deployable on a single machine or LAN with no extra services.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"

LANGUAGE_CODE = "en-au"
TIME_ZONE = "Pacific/Port_Moresby"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded documents are private. MEDIA_URL is deliberately not set, so files are never served
# directly: they are streamed by applications.views.document_download after a permission check.
MEDIA_ROOT = BASE_DIR / "private_media"

# Every uploaded file is encrypted on disk.
STORAGES = {
    "default": {"BACKEND": "accounts.crypto.EncryptedFileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def _encryption_keys():
    keys = [k.strip() for k in os.environ.get("MIHL_ENCRYPTION_KEYS", "").split(",") if k.strip()]
    if keys:
        return keys
    if not DEBUG:
        raise ImproperlyConfigured(
            "Set MIHL_ENCRYPTION_KEYS. Create a key with: python manage.py generate_encryption_key"
        )
    # Development only: a key derived from SECRET_KEY so the project runs out of the box.
    return [base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()).decode()]


ENCRYPTION_KEYS = _encryption_keys()

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
EMAIL_BACKEND = os.environ.get("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")

# Portal rules
MAX_UPLOAD_MB = int(os.environ.get("MIHL_MAX_UPLOAD_MB", "5"))
# Number of committee members who must approve (or reject) before the application is decided.
REVIEW_APPROVALS_REQUIRED = int(os.environ.get("MIHL_APPROVALS_REQUIRED", "2"))

MIHL_DEPOSIT_INSTRUCTIONS = os.environ.get(
    "MIHL_DEPOSIT_INSTRUCTIONS",
    "Bank details will be provided by MIHL. Use your deposit reference as the payment reference.",
)

# Share purchases. If a price per share (in kina) is set, the total value on an application must equal shares x price.
MIHL_SHARE_PRICE = os.environ.get("MIHL_SHARE_PRICE", "").strip() or None

# Printed at the top of the share purchase application form (PDF). Check these against the paper form.
MIHL_FORM_CONTACT = [
    "Morobe Investment Holdings Limited,",
    "P.O Box 3504,",
    "3rd Street, Top Town, Suite 11, Post Office Building,",
    "Lae, Morobe Province,",
    "Papua New Guinea.",
    "Landline: 472 0073 | Phone (WhatsApp): 7726 8794",
    "Email: morobeinvestment@mihl.com.pg or admin@mihl.com.pg",
]

SESSION_COOKIE_AGE = 60 * 60 * 8  # sign members out after 8 hours
X_FRAME_OPTIONS = "DENY"

if not DEBUG:
    _https = os.environ.get("DJANGO_HTTPS", "1") == "1"
    SESSION_COOKIE_SECURE = _https
    CSRF_COOKIE_SECURE = _https
    SECURE_SSL_REDIRECT = _https
    SECURE_HSTS_SECONDS = 31536000 if _https else 0
    if os.environ.get("DJANGO_BEHIND_PROXY", "0") == "1":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# Board finance reports and snapshots run on a worker thread so the page does not wait.
# Set to False to run them only with `python manage.py run_report_jobs`.
MIHL_BACKGROUND_REPORTS = os.environ.get("MIHL_BACKGROUND_REPORTS", "1") != "0"
