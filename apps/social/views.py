"""Follow/unfollow toggle, followers and following pages."""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Profile
from apps.core.pagination import paginate
from apps.posts.models import Post, SavedPost
from apps.posts.services import attach_like_state, attach_saved_state
from apps.social.models import Follow
from apps.social.services import (
    follow_user,
    unfollow_user,
    is_following,
    follower_count,
    following_count,
    followers_query,
    follows_query,
)
User = get_user_model()


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or request.content_type == "application/json"
    )


@login_required
@require_POST
def toggle_follow(request, username):
    """POST: follow or unfollow another user.

    Browsers get a redirect back to the profile; AJAX/profile-card requests get
    a JSON payload with the updated follow state and counts.
    """
    user = request.user
    target = get_object_or_404(User, username=username)

    if user == target:
        if _wants_json(request):
            return JsonResponse(
                {"detail": "You cannot follow yourself."}, status=403
            )
        raise PermissionDenied("You cannot follow yourself.")

    if is_following(user, target):
        unfollow_user(user, target)
        action = "unfollow"
        messages.success(request, f"You unfollowed {target.username}.")
    else:
        follow_user(user, target)
        action = "follow"
        messages.success(request, f"You started following {target.username}.")

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "type": action,
                "following": action == "follow",
                "followers_count": follower_count(target),
                "following_count": following_count(user),
            }
        )
    return redirect("accounts:profile_detail", username=username)


def profile_card(request, username):
    """Lazy HTML fragment describing a user for the hover profile card.

    Loaded on demand by static/js/social-ui.js so feed pages keep their
    constant query counts.
    """
    card_user = get_object_or_404(
        User.objects.select_related("profile").annotate(
            card_followers=Count("follower_relations", distinct=True),
            card_following=Count("following_relations", distinct=True),
            card_posts=Count("posts", distinct=True),
        ),
        username=username,
    )
    recent_posts = list(
        Post.objects.filter(author=card_user)
        .only("pk", "image", "created_at")
        .order_by("-created_at", "-pk")[:6]
    )
    is_owner = (
        request.user.is_authenticated and request.user.pk == card_user.pk
    )
    following = (
        is_following(request.user, card_user)
        if request.user.is_authenticated
        else False
    )
    return render(
        request,
        "social/_profile_card.html",
        {
            "card_user": card_user,
            "profile": card_user.profile,
            "recent_posts": recent_posts,
            "followers_count": card_user.card_followers,
            "following_count": card_user.card_following,
            "posts_count": card_user.card_posts,
            "is_owner": is_owner,
            "following": following,
        },
    )


def followers_list(request, username):
    """Public list of users who follow *username*.

    Paginated, with avatar, username, and profile link.
    """
    target = get_object_or_404(User, username=username)
    follows = followers_query(target)
    paginator = Paginator(follows, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    is_owner = request.user.is_authenticated and request.user.pk == target.pk
    return render(
        request,
        "social/followers.html",
        {
            "profile_user": target,
            "page_obj": page_obj,
            "is_owner": is_owner,
            "follow_type": "followers",
        },
    )


def following_list(request, username):
    """Public list of users that *username* follows."""

    target = get_object_or_404(User, username=username)
    follows = follows_query(target)
    paginator = Paginator(follows, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    is_owner = request.user.is_authenticated and request.user.pk == target.pk
    return render(
        request,
        "social/following.html",
        {
            "profile_user": target,
            "page_obj": page_obj,
            "is_owner": is_owner,
            "follow_type": "following",
        },
    )


def user_search(request):
    """Discover real photos or search users by username / display name."""
    query = request.GET.get("q", "").strip()
    requested_tab = request.GET.get("tab")
    if requested_tab in ("photos", "people"):
        tab = requested_tab
    else:
        tab = "people" if query else "photos"

    context = {"query": query, "tab": tab}
    if tab == "photos":
        photos = (
            Post.objects.select_related("author__profile")
            .annotate(
                like_count=Count("likes", distinct=True),
                comment_count=Count("comments", distinct=True),
            )
            .order_by("-created_at", "-pk")
        )
        page_obj = paginate(request, photos)
        context.update(
            {
                "page_obj": page_obj,
                "photo_posts": attach_saved_state(
                    attach_like_state(page_obj.object_list, request.user),
                    request.user,
                ),
                "results": [],
                "extra_query": urlencode({"tab": "photos"}),
            }
        )
    else:
        users = User.objects.select_related("profile")
        if query:
            users = users.filter(
                Q(username__icontains=query) | Q(profile__display_name__icontains=query)
            ).order_by("username", "pk")
        else:
            users = users.none()

        page_obj = Paginator(users, 10).get_page(request.GET.get("page"))
        context.update(
            {
                "page_obj": page_obj,
                "results": page_obj.object_list,
                "extra_query": urlencode({"q": query}) if query else "",
            }
        )
    return render(request, "social/user_search.html", context)


def profile_detail(request, username):
    """Public profile detail with follower/following counts and toggle button."""

    user = get_object_or_404(
        User.objects.prefetch_related("following_relations", "follower_relations"),
        username=username,
    )
    profile, _ = Profile.objects.get_or_create(user=user)
    is_owner = user.pk == request.user.pk if request.user.is_authenticated else False
    following = is_following(request.user, user) if request.user.is_authenticated else False
    following_count_val = following_count(user)
    followers_count_val = follower_count(user)

    active_tab = (
        "saved"
        if is_owner and request.GET.get("tab") == "saved"
        else "posts"
    )
    if active_tab == "saved":
        user_posts = (
            Post.objects.filter(saves__user=user)
            .select_related("author__profile")
            .annotate(
                like_count=Count("likes", distinct=True),
                comment_count=Count("comments", distinct=True),
            )
            .order_by("-saves__created_at", "-pk")
        )
    else:
        user_posts = (
            Post.objects.filter(author=user)
            .select_related("author__profile")
            .annotate(
                like_count=Count("likes", distinct=True),
                comment_count=Count("comments", distinct=True),
            )
            .order_by("-created_at", "-pk")
        )
    post_count = Post.objects.filter(author=user).count()
    saved_count = (
        SavedPost.objects.filter(user=user).count() if is_owner else 0
    )
    page_obj = paginate(request, user_posts)

    return render(
        request,
        "social/profile.html",
        {
            "profile_user": user,
            "profile": profile,
            "page_obj": page_obj,
            "posts": attach_saved_state(
                attach_like_state(page_obj.object_list, request.user),
                request.user,
            ),
            "is_owner": is_owner,
            "active_tab": active_tab,
            "extra_query": "tab=saved" if active_tab == "saved" else "",
            "post_count": post_count,
            "saved_count": saved_count,
            "following": following,
            "following_count": following_count_val,
            "followers_count": followers_count_val,
        },
    )
