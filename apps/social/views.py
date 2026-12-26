"""Follow/unfollow toggle, followers and following pages."""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Profile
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


@login_required
@require_POST
def toggle_follow(request, username):
    """POST: follow or unfollow another user, redirecting to their profile."""
    user = request.user
    target = get_object_or_404(User, username=username)

    if user == target:
        raise PermissionDenied("You cannot follow yourself.")

    if is_following(user, target):
        unfollow_user(user, target)
        messages.success(request, f"You unfollowed {target.username}.")
    else:
        follow_user(user, target)
        messages.success(request, f"You started following {target.username}.")

    return redirect("social:profile_detail", username=username)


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
    """Search users by username or display name, case-insensitively."""
    query = request.GET.get("q", "").strip()
    users = User.objects.select_related("profile")
    if query:
        users = users.filter(
            Q(username__icontains=query) | Q(profile__display_name__icontains=query)
        ).order_by("username", "pk")
    else:
        users = users.none()

    page_obj = Paginator(users, 10).get_page(request.GET.get("page"))
    return render(
        request,
        "social/user_search.html",
        {
            "query": query,
            "page_obj": page_obj,
            "results": page_obj.object_list,
            "extra_query": urlencode({"q": query}) if query else "",
        },
    )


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

    return render(
        request,
        "social/profile.html",
        {
            "profile_user": user,
            "profile": profile,
            "is_owner": is_owner,
            "following": following,
            "following_count": following_count_val,
            "followers_count": followers_count_val,
        },
    )
