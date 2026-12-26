"""Convenience script to verify Django migrations are up to date."""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402

if __name__ == "__main__":
    call_command("makemigrations", "--check", "--dry-run")
    print("No migration changes needed - all migrations up to date")
