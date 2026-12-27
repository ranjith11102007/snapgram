from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "recipient",
        "actor",
        "notification_type",
        "post",
        "comment",
        "is_read",
        "created_at",
        "read_at",
    )
    list_filter = ("notification_type", "is_read", "created_at")
    search_fields = (
        "recipient__username",
        "actor__username",
        "post__caption",
        "comment__text",
    )
    raw_id_fields = ("recipient", "actor", "post", "comment")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("recipient", "actor", "post", "comment")
    list_per_page = 50
