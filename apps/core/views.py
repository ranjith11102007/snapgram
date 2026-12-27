"""Shared infrastructure views and the public home feed."""

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Count, Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import redirect, render

from apps.posts.models import Post, SavedPost
from apps.posts.services import attach_like_state
from apps.social.models import Follow
from apps.stories.services import story_authors_for

from .pagination import paginate


def _suggested_users(user, limit=5):
    """A bounded set of real users the viewer does not already follow."""
    already_followed = Follow.objects.filter(
        follower=user, following_id=OuterRef("pk")
    )
    return (
        get_user_model()
        .objects.filter(is_active=True)
        .exclude(pk=user.pk)
        .annotate(is_followed=Exists(already_followed))
        .filter(is_followed=False)
        .select_related("profile")
        .order_by("username")[:limit]
    )


def landing_page(request):
    """Public landing page; signed-in visitors go straight to the feed."""
    if request.user.is_authenticated:
        return redirect("core:home")
    return render(request, "core/landing.html")


def home_feed(request):
    """All public posts, newest first, paginated, with flat query counts."""
    posts = (
        Post.objects.select_related("author__profile")
        .annotate(like_count=Count("likes"))
        .order_by("-created_at", "-pk")
    )
    if request.user.is_authenticated:
        posts = posts.annotate(
            user_saved=Exists(
                SavedPost.objects.filter(
                    user=request.user, post_id=OuterRef("pk")
                )
            )
        )
    page_obj = paginate(request, posts)
    context = {
        "page_obj": page_obj,
        "posts": attach_like_state(page_obj.object_list, request.user),
        "story_authors": story_authors_for(request.user),
    }
    if request.user.is_authenticated:
        context["suggested_users"] = _suggested_users(request.user)
    return render(request, "core/home.html", context)


def health_check(request):
    """Verify that the application and PostgreSQL database are reachable."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})
