from django.contrib import admin
from django.db.models import Count

from .models import Conversation, Message


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user_a",
        "user_b",
        "message_total",
        "created_at",
        "updated_at",
    )
    search_fields = ("user_a__username", "user_b__username")
    raw_id_fields = ("user_a", "user_b")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "updated_at"
    ordering = ("-updated_at",)
    list_select_related = ("user_a", "user_b")
    list_per_page = 50

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(admin_message_total=Count("messages", distinct=True))
        )

    @admin.display(description="Messages", ordering="admin_message_total")
    def message_total(self, obj):
        return obj.admin_message_total


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "conversation",
        "sender",
        "short_text",
        "post",
        "created_at",
        "read_at",
    )
    list_filter = ("created_at", "read_at")
    search_fields = ("sender__username", "text", "post__caption")
    raw_id_fields = ("conversation", "sender", "post")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("conversation", "sender", "post")
    list_per_page = 50

    @admin.display(description="Message")
    def short_text(self, obj):
        if len(obj.text) <= 80:
            return obj.text
        return obj.text[:80] + "..."
