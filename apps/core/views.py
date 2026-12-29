"""Shared infrastructure views and the signed-in home feed."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.db.models import Count, Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.posts.models import Post, SavedPost
from apps.posts.services import attach_like_state
from apps.social.models import Follow
from apps.stories.services import story_authors_for

from .forms import ContentReportForm
from .models import ContentReport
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


@login_required
def create_choice(request):
    """No-JavaScript fallback chooser for creating a post or a reel."""
    return render(request, "core/create_choice.html")


def home_feed(request):
    """Signed-in home feed; anonymous visitors are sent to the landing page."""
    if not request.user.is_authenticated:
        return redirect("core:landing")
    posts = (
        Post.objects.select_related("author__profile")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .annotate(
            user_saved=Exists(
                SavedPost.objects.filter(
                    user=request.user, post_id=OuterRef("pk")
                )
            )
        )
        .order_by("-created_at", "-pk")
    )
    page_obj = paginate(request, posts)
    context = {
        "page_obj": page_obj,
        "posts": attach_like_state(page_obj.object_list, request.user),
        "story_authors": story_authors_for(request.user),
        "suggested_users": _suggested_users(request.user),
    }
    return render(request, "core/home.html", context)


def _already_reported(reporter, *, post=None, reported_user=None):
    """True when the user already has an active report for this target."""
    active = [ContentReport.Status.OPEN, ContentReport.Status.REVIEWING]
    if post is not None:
        return ContentReport.objects.filter(
            reporter=reporter, post=post, status__in=active
        ).exists()
    return ContentReport.objects.filter(
        reporter=reporter,
        reported_user=reported_user,
        post__isnull=True,
        status__in=active,
    ).exists()


@login_required
def report_post(request, pk):
    """Report a post for moderator review (GET form, POST creates the report)."""
    post = get_object_or_404(
        Post.objects.select_related("author__profile"), pk=pk
    )
    if post.author_id == request.user.pk:
        messages.info(request, "You cannot report your own post.")
        return redirect("posts:detail", pk=post.pk)
    if _already_reported(request.user, post=post):
        messages.info(
            request,
            "You already reported this post. Our moderators will review it.",
        )
        return redirect("posts:detail", pk=post.pk)

    if request.method == "POST":
        form = ContentReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.reporter = request.user
            report.post = post
            report.reported_user = post.author
            report.save()
            messages.success(
                request,
                "Thanks. Our moderators will review this post.",
            )
            return redirect("posts:detail", pk=post.pk)
    else:
        form = ContentReportForm()

    return render(
        request,
        "core/report_form.html",
        {
            "form": form,
            "report_kind": "post",
            "target_post": post,
            "target_user": post.author,
            "report_title": "Report reel" if post.is_reel else "Report post",
            "cancel_url": reverse("posts:detail", args=[post.pk]),
        },
    )


@login_required
def report_user(request, username):
    """Report a member for moderator review (GET form, POST creates the report)."""
    target = get_object_or_404(
        get_user_model().objects.select_related("profile"), username=username
    )
    if target.pk == request.user.pk:
        messages.info(request, "You cannot report your own account.")
        return redirect("accounts:profile_detail", username=target.username)
    if _already_reported(request.user, reported_user=target):
        messages.info(
            request,
            "You already reported this account. Our moderators will review it.",
        )
        return redirect("accounts:profile_detail", username=target.username)

    if request.method == "POST":
        form = ContentReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.reporter = request.user
            report.reported_user = target
            report.save()
            messages.success(
                request,
                "Thanks. Our moderators will review this account.",
            )
            return redirect("accounts:profile_detail", username=target.username)
    else:
        form = ContentReportForm()

    return render(
        request,
        "core/report_form.html",
        {
            "form": form,
            "report_kind": "user",
            "target_user": target,
            "report_title": "Report @" + target.username,
            "cancel_url": reverse(
                "accounts:profile_detail", args=[target.username]
            ),
        },
    )


def health_check(request):
    """Verify that the application and PostgreSQL database are reachable."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})
