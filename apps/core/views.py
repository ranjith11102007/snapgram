"""Shared infrastructure views and the public home feed."""

from django.db import connection
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render

from apps.posts.models import Post
from apps.posts.services import attach_like_state

from .pagination import paginate


def home_feed(request):
    """All public posts, newest first, paginated, with flat like-state queries."""
    posts = (
        Post.objects.select_related("author__profile")
        .annotate(like_count=Count("likes"))
        .order_by("-created_at", "-pk")
    )
    page_obj = paginate(request, posts)
    return render(
        request,
        "core/home.html",
        {
            "page_obj": page_obj,
            "posts": attach_like_state(page_obj.object_list, request.user),
        },
    )


def health_check(request):
    """Verify that the application and PostgreSQL database are reachable."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})
