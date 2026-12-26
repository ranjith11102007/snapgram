"""WSGI entry point for SNAPGRAM."""

import os

from django.core.wsgi import get_wsgi_application

# Fail closed: serving defaults to production settings, never DEBUG=True.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
