"""Django admin registration for the staff abuse-report moderation queue."""

from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import Truncator

from .models import ContentReport


@admin.register(ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "reason",
        "target_summary",
        "details_preview",
        "reporter",
        "status",
        "created_at",
        "reviewed_by",
        "reviewed_at",
    )
    list_filter = ("status", "reason", "created_at")
    search_fields = (
        "reporter__username",
        "reported_user__username",
        "post__caption",
        "post__author__username",
        "details",
    )
    list_select_related = (
        "reporter",
        "reported_user",
        "post__author",
        "reviewed_by",
    )
    readonly_fields = (
        "reporter",
        "reported_user",
        "post",
        "target_link",
        "created_at",
        "reviewed_by",
        "reviewed_at",
    )
    fields = (
        "reporter",
        "reported_user",
        "post",
        "target_link",
        "reason",
        "details",
        "status",
        "created_at",
        "reviewed_by",
        "reviewed_at",
    )
    actions = ("mark_reviewing", "mark_resolved", "mark_dismissed")
    date_hierarchy = "created_at"
    ordering = ("-created_at", "-pk")
    list_per_page = 50
    list_display_links = ("id", "reason")

    @admin.display(description="Target")
    def target_summary(self, obj):
        if obj.post_id:
            if obj.post is not None:
                return f"Post #{obj.post_id} by @{obj.post.author.username}"
            return f"Post #{obj.post_id} (deleted)"
        if obj.reported_user_id:
            if obj.reported_user is not None:
                return f"@{obj.reported_user.username}"
            return f"User #{obj.reported_user_id} (deleted)"
        return "Deleted target"

    @admin.display(description="Details")
    def details_preview(self, obj):
        if not obj.details:
            return "—"
        return Truncator(obj.details).chars(80)

    @admin.display(description="Content link")
    def target_link(self, obj):
        url = obj.target_url
        if not url:
            return "Target no longer exists"
        label = "Open reported post" if obj.post_id else "Open reported profile"
        return format_html(
            '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>',
            url,
            label,
        )

    def save_model(self, request, obj, form, change):
        self._apply_reviewer(obj, request.user)
        super().save_model(request, obj, form, change)

    @staticmethod
    def _apply_reviewer(report, reviewer):
        if report.status == ContentReport.Status.OPEN:
            report.reviewed_by = None
            report.reviewed_at = None
        else:
            report.reviewed_by = reviewer
            report.reviewed_at = timezone.now()

    def _set_status(self, request, queryset, status):
        now = timezone.now()
        if status == ContentReport.Status.OPEN:
            updated = queryset.update(
                status=status, reviewed_by=None, reviewed_at=None
            )
        else:
            updated = queryset.update(
                status=status, reviewed_by=request.user, reviewed_at=now
            )
        self.message_user(
            request,
            f"Marked {updated} report(s) as {status}.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Mark selected reports as reviewing")
    def mark_reviewing(self, request, queryset):
        self._set_status(request, queryset, ContentReport.Status.REVIEWING)

    @admin.action(description="Mark selected reports as resolved")
    def mark_resolved(self, request, queryset):
        self._set_status(request, queryset, ContentReport.Status.RESOLVED)

    @admin.action(description="Mark selected reports as dismissed")
    def mark_dismissed(self, request, queryset):
        self._set_status(request, queryset, ContentReport.Status.DISMISSED)
