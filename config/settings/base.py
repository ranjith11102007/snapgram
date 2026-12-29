"""Shared Django settings for SNAPGRAM."""

from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from decouple import config as env

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def parse_database_url(database_url):
    """Parse a PostgreSQL DATABASE_URL into Django DATABASES values.

    Render (and similar hosts) supply a single DATABASE_URL. Explicit DB_*
    environment variables still take precedence when present. External hosts
    default to sslmode=require; localhost defaults to sslmode=disable.
    """
    if not database_url:
        return {}
    parsed = urlparse(database_url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ValueError("Only postgresql:// DATABASE_URL values are supported.")
    host = parsed.hostname or "127.0.0.1"
    params = parse_qs(parsed.query)
    sslmode = params.get("sslmode", [None])[0] or (
        "disable" if host in {"localhost", "127.0.0.1"} else "require"
    )
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path.lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": host,
        "PORT": str(parsed.port or 5432),
        "OPTIONS": {"sslmode": sslmode},
    }

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = [
    host.strip()
    for host in env("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "apps.core.admin_config.SnapgramAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.accounts",
    "apps.posts",
    "apps.social",
    "apps.notifications",
    "apps.stories",
    "apps.chat",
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
                "apps.notifications.context_processors.unread_notifications",
                "apps.stories.context_processors.active_story_count",
                "apps.chat.context_processors.unread_chat_count",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL only; credentials via DATABASE_URL or explicit DB_* env vars.
# Explicit DB_* values take precedence so local .env settings keep working.
_url_db = parse_database_url(env("DATABASE_URL", default=""))
_db_host_override = env("DB_HOST", default="")
DATABASES = {
    "default": {
        "ENGINE": _url_db.get("ENGINE", "django.db.backends.postgresql"),
        "NAME": env("DB_NAME", default=_url_db.get("NAME", "snapgram")),
        "USER": env("DB_USER", default=_url_db.get("USER", "snapgram")),
        "PASSWORD": env("DB_PASSWORD", default=_url_db.get("PASSWORD", "")),
        "HOST": _db_host_override or _url_db.get("HOST", "127.0.0.1"),
        "PORT": env("DB_PORT", default=_url_db.get("PORT", "5432")),
        "CONN_MAX_AGE": env("DB_CONN_MAX_AGE", default=0, cast=int),
    }
}
_db_sslmode = env("DB_SSLMODE", default="")
if _db_sslmode:
    DATABASES["default"]["OPTIONS"] = {"sslmode": _db_sslmode}
elif _url_db.get("OPTIONS") and not _db_host_override:
    DATABASES["default"]["OPTIONS"] = _url_db["OPTIONS"]

# Django admin and production deployment checks are opt-in outside development.
ENABLE_DJANGO_ADMIN = env("ENABLE_DJANGO_ADMIN", default=False, cast=bool)
PRODUCTION_CHECKS_ENABLED = False

# Declared before the first migration; Phase 1 adds Profile and signals.
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # 14 days

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Uploads are validated further in application services (photos and videos).
# Reels and story videos may be up to 50 MB; large files spill to temporary storage on disk.
DATA_UPLOAD_MAX_MEMORY_SIZE = 60 * 1024 * 1024  # 60 MB, allows multipart overhead
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024  # 5 MB in memory per file

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
