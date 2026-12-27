from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html

from .models import Profile, User


@admin.register(User)
class SnapgramUserAdmin(UserAdmin):
    list_display = (
        "username",
        "email",
        "profile_name",
        "is_active",
        "is_staff",
        "is_superuser",
        "date_joined",
    )
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = (
        "username",
        "email",
        "first_name",
        "last_name",
        "profile__display_name",
    )
    ordering = ("-date_joined",)
    date_hierarchy = "date_joined"
    list_select_related = ("profile",)
    list_per_page = 50

    @admin.display(description="Display name", ordering="profile__display_name")
    def profile_name(self, obj):
        profile = getattr(obj, "profile", None)
        return profile.public_name if profile else ""


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "display_name",
        "location",
        "avatar_preview",
        "updated_at",
    )
    search_fields = (
        "user__username",
        "user__email",
        "display_name",
        "location",
        "bio",
    )
    list_select_related = ("user",)
    readonly_fields = ("avatar_preview", "updated_at")
    ordering = ("-updated_at",)
    list_per_page = 50

    @admin.display(description="Avatar")
    def avatar_preview(self, obj):
        if not obj.avatar:
            return "No avatar"
        return format_html(
            '<img src="{}" alt="" '
            'style="width:48px;height:48px;object-fit:cover;border-radius:50%;">',
            obj.avatar.url,
        )
