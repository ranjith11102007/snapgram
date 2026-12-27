from django.contrib import admin
from django.db.models import Count
from django.utils import timezone
from django.utils.html import format_html

from .models import Story, StoryItem, StoryReaction, StoryReply, StoryView


class StoryItemInline(admin.TabularInline):
    model = StoryItem
    extra = 0
    fields = (
        "position",
        "image",
        "video",
        "media_preview",
        "trim_start_ms",
        "trim_end_ms",
        "caption",
        "created_at",
    )
    readonly_fields = ("media_preview", "created_at")

    @admin.display(description="Preview")
    def media_preview(self, obj):
        if not obj.pk:
            return "Save the story item to preview media."
        if obj.video:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener">Open {} video</a>',
                obj.video.url,
                obj.video_type,
            )
        if obj.image:
            return format_html(
                '<img src="{}" alt="" '
                'style="width:64px;height:64px;object-fit:cover;border-radius:6px;">',
                obj.image.url,
            )
        return "No media"


@admin.register(Story)
class StoryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "author",
        "is_active",
        "item_total",
        "view_total",
        "created_at",
        "expires_at",
    )
    search_fields = ("author__username", "items__caption")
    raw_id_fields = ("author",)
    readonly_fields = ("created_at", "item_total", "view_total", "is_active")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("author",)
    inlines = (StoryItemInline,)
    list_per_page = 50

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                admin_item_total=Count("items", distinct=True),
                admin_view_total=Count("views", distinct=True),
            )
        )

    @admin.display(description="Active", boolean=True)
    def is_active(self, obj):
        return obj.expires_at > timezone.now()

    @admin.display(description="Items", ordering="admin_item_total")
    def item_total(self, obj):
        return obj.admin_item_total

    @admin.display(description="Views", ordering="admin_view_total")
    def view_total(self, obj):
        return obj.admin_view_total


@admin.register(StoryItem)
class StoryItemAdmin(admin.ModelAdmin):
    list_display = ("id", "story", "media_kind", "caption", "created_at")
    list_filter = ("created_at",)
    search_fields = ("story__author__username", "caption")
    raw_id_fields = ("story",)
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("story__author",)
    list_per_page = 50

    @admin.display(description="Media")
    def media_kind(self, obj):
        return "Video" if obj.video else "Photo"


@admin.register(StoryView)
class StoryViewAdmin(admin.ModelAdmin):
    list_display = ("id", "story", "viewer", "viewed_at")
    list_filter = ("viewed_at",)
    search_fields = ("story__author__username", "viewer__username")
    raw_id_fields = ("story", "viewer")
    date_hierarchy = "viewed_at"
    ordering = ("-viewed_at",)
    list_select_related = ("story__author", "viewer")
    list_per_page = 50


@admin.register(StoryReaction)
class StoryReactionAdmin(admin.ModelAdmin):
    list_display = ("id", "story", "actor", "emoji", "created_at")
    list_filter = ("emoji", "created_at")
    search_fields = ("story__author__username", "actor__username")
    raw_id_fields = ("story", "actor")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("story__author", "actor")
    list_per_page = 50


@admin.register(StoryReply)
class StoryReplyAdmin(admin.ModelAdmin):
    list_display = ("id", "story", "actor", "short_text", "created_at")
    list_filter = ("created_at",)
    search_fields = ("story__author__username", "actor__username", "text")
    raw_id_fields = ("story", "actor")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("story__author", "actor")
    list_per_page = 50

    @admin.display(description="Reply")
    def short_text(self, obj):
        if len(obj.text) <= 80:
            return obj.text
        return obj.text[:80] + "..."
