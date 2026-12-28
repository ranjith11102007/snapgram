"""Root URL configuration for SNAPGRAM."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

def admin_urlpatterns():
    """Expose the Django admin only when explicitly enabled (always on in dev)."""
    if settings.ENABLE_DJANGO_ADMIN:
        return [path("django-admin/", admin.site.urls)]
    return []


urlpatterns = [
    *admin_urlpatterns(),
    path("reels/", include("apps.posts.reel_urls")),
    path("posts/", include("apps.posts.urls")),
    path("u/", include("apps.social.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("stories/", include("apps.stories.urls")),
    path("chat/", include("apps.chat.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
