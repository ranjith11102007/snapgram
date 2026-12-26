"""Deployment safety checks registered when production settings are active."""

from django.conf import settings
from django.core.checks import Error, Warning, register

PLACEHOLDER_SECRET_KEYS = {
    "replace-with-a-long-random-secret-generated-locally",
    "change-me",
    "changeme",
    "secret",
}


@register()
def check_production_configuration(app_configs, **kwargs):
    """Fail fast on misconfigured production deployments."""
    if settings.DEBUG or not getattr(settings, "PRODUCTION_CHECKS_ENABLED", False):
        return []

    errors = []
    warnings = []

    if not settings.ALLOWED_HOSTS or "*" in settings.ALLOWED_HOSTS:
        errors.append(
            Error(
                "ALLOWED_HOSTS must list the exact production hostname(s) and must not contain '*'.",
                hint="Set ALLOWED_HOSTS=your-app.onrender.com in the environment.",
                id="snapgram.E001",
            )
        )

    if not settings.CSRF_TRUSTED_ORIGINS:
        errors.append(
            Error(
                "CSRF_TRUSTED_ORIGINS must include the production https origin.",
                hint="Set CSRF_TRUSTED_ORIGINS=https://your-app.onrender.com.",
                id="snapgram.E002",
            )
        )
    elif any(
        not origin.startswith("https://") for origin in settings.CSRF_TRUSTED_ORIGINS
    ):
        errors.append(
            Error(
                "Every CSRF_TRUSTED_ORIGINS entry must start with 'https://'.",
                id="snapgram.E003",
            )
        )

    secret_key = settings.SECRET_KEY
    if (
        len(secret_key) < 50
        or secret_key.startswith("django-insecure-")
        or secret_key.lower() in PLACEHOLDER_SECRET_KEYS
    ):
        errors.append(
            Error(
                "SECRET_KEY is missing, too short, or a known placeholder.",
                hint="Generate a fresh 50+ character random key for production.",
                id="snapgram.E004",
            )
        )

    default_storage = settings.STORAGES["default"]["BACKEND"]
    if default_storage.endswith("FileSystemStorage"):
        errors.append(
            Error(
                "FileSystemStorage is ephemeral on Render and uploaded media cannot be served with DEBUG=False.",
                hint="Set STORAGE_BACKEND=storages.backends.s3.S3Storage and configure AWS_* environment variables.",
                id="snapgram.E005",
            )
        )

    if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
        errors.append(
            Error(
                "console.EmailBackend leaks password-reset links into logs and does not deliver email.",
                hint="Configure an SMTP backend via EMAIL_BACKEND and EMAIL_* environment variables.",
                id="snapgram.E006",
            )
        )

    if settings.SECURE_HSTS_INCLUDE_SUBDOMAINS or settings.SECURE_HSTS_PRELOAD:
        warnings.append(
            Warning(
                "HSTS includeSubDomains/preload can affect other subdomains on shared or custom domains.",
                hint="Only enable after verifying all subdomains support HTTPS.",
                id="snapgram.W001",
            )
        )

    return errors + warnings
