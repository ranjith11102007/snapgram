"""Development settings: local PostgreSQL, local media, console email."""

from decouple import config as env

from .base import *  # noqa: F403, F401

DEBUG = env("DEBUG", default=True, cast=bool)
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
ENABLE_DJANGO_ADMIN = True

# Local filesystem media/ and static/ are served by Django in development.
STORAGES = {
    **STORAGES,  # noqa: F405
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
