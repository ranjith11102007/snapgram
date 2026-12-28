from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html

from .models import Comment, Post, PostLike, SavedPost


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "author",
        "photo_preview",
        "like_total",
        "comment_total",
        "created_at",
        "updated_at",
    )
    list_filter = ("created_at",)
    search_fields = ("author__username", "caption")
    raw_id_fields = ("author",)
    readonly_fields = ("photo_preview", "created_at", "updated_at")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("author",)
    list_per_page = 50

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                admin_like_total=Count("likes", distinct=True),
                admin_comment_total=Count("comments", distinct=True),
            )
        )

    @admin.display(description="Media")
    def photo_preview(self, obj):
        if obj.video:
            return format_html(
                '<video src="{}" muted playsinline preload="metadata" '
                'style="width:56px;height:56px;object-fit:cover;border-radius:6px;'
                'background:#000;" aria-label="Reel preview"></video>',
                obj.video.url,
            )
        if not obj.image:
            return "No media"
        return format_html(
            '<img src="{}" alt="" '
            'style="width:56px;height:56px;object-fit:cover;border-radius:6px;">',
            obj.image.url,
        )

    @admin.display(description="Likes", ordering="admin_like_total")
    def like_total(self, obj):
        return obj.admin_like_total

    @admin.display(description="Comments", ordering="admin_comment_total")
    def comment_total(self, obj):
        return obj.admin_comment_total


@admin.register(PostLike)
class PostLikeAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "post", "created_at")
    list_filter = ("created_at",)
    search_fields = ("user__username", "post__caption")
    raw_id_fields = ("user", "post")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("user", "post")
    list_per_page = 50


@admin.register(SavedPost)
class SavedPostAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "post", "created_at")
    list_filter = ("created_at",)
    search_fields = ("user__username", "post__caption")
    raw_id_fields = ("user", "post")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("user", "post")
    list_per_page = 50


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "short_text", "created_at")
    list_filter = ("created_at",)
    search_fields = ("author__username", "post__caption", "text")
    raw_id_fields = ("post", "author")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_select_related = ("post", "author")
    list_per_page = 50

    @admin.display(description="Comment")
    def short_text(self, obj):
        if len(obj.text) <= 80:
            return obj.text
        return obj.text[:80] + "..."
