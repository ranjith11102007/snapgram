"""SNAPGRAM-branded Django admin site with staff-only reports."""

from django.contrib.admin import AdminSite
from django.http import Http404, HttpResponse
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone

from .admin_reports import REPORT_EXPORTS, build_report_overview, export_report_csv


class SnapgramAdminSite(AdminSite):
    site_header = "SNAPGRAM administration"
    site_title = "SNAPGRAM admin"
    index_title = "SNAPGRAM dashboard"
    index_template = "admin/index.html"
    reports_template = "admin/reports.html"

    def each_context(self, request):
        context = super().each_context(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff:
            from .models import ContentReport

            context["open_abuse_report_count"] = ContentReport.objects.filter(
                status__in=[
                    ContentReport.Status.OPEN,
                    ContentReport.Status.REVIEWING,
                ]
            ).count()
        return context

    def get_urls(self):
        urls = [
            path(
                "reports/",
                self.admin_view(self.reports_view),
                name="reports",
            ),
            path(
                "reports/export/<slug:key>/",
                self.admin_view(self.report_export_view),
                name="report_export",
            ),
        ]
        return urls + super().get_urls()

    def reports_view(self, request):
        request.current_app = self.name
        context = {
            **self.each_context(request),
            "title": "Reports",
            "subtitle": "Read-only summaries and CSV exports",
            "reports": build_report_overview(),
        }
        return TemplateResponse(request, self.reports_template, context)

    def report_export_view(self, request, key):
        if key not in REPORT_EXPORTS:
            raise Http404("Unknown report")
        csv_text = export_report_csv(key)
        if csv_text is None:
            raise Http404("Unknown report")
        timestamp = timezone.now().strftime("%Y%m%d")
        response = HttpResponse(
            csv_text,
            content_type="text/csv; charset=utf-8",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="snapgram-{key}-{timestamp}.csv"'
        )
        return response
