"""Administration app configuration with SNAPGRAM branding and reports."""

from django.contrib.admin.apps import AdminConfig


class SnapgramAdminConfig(AdminConfig):
    default_site = "apps.core.admin_site.SnapgramAdminSite"
