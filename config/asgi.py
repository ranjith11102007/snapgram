"""ASGI entry point for SNAPGRAM."""

import os

from django.core.asgi import get_asgi_application

# Fail closed: serving defaults to production settings, never DEBUG=True.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_asgi_application()
