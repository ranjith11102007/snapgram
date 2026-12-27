"""Registration, authentication, and public profile views."""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from apps.core.pagination import paginate
from apps.posts.models import Post
from apps.posts.services import attach_like_state
from apps.social.services import follower_count, following_count, is_following

from .forms import ProfileEditForm, RegistrationForm
from .models import Profile, User
from .services import delete_avatar_file


def register(request):
    if request.user.is_authenticated:
        return redirect("core:home")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            Profile.objects.get_or_create(user=user)
            login(request, user)
            messages.success(request, f"Welcome to SNAPGRAM, {user.username}!")
            return redirect("core:home")
    else:
        form = RegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


class SnapgramLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


class SnapgramLogoutView(LogoutView):
    # Django's LogoutView only accepts POST (CSRF-protected).
    next_page = reverse_lazy("accounts:login")


class SnapgramPasswordResetView(PasswordResetView):
    template_name = "registration/password_reset_form.html"
    success_url = reverse_lazy("accounts:password_reset_done")


class SnapgramPasswordResetDoneView(PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class SnapgramPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class SnapgramPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


@login_required
def own_profile(request):
    return redirect("accounts:profile_detail", username=request.user.username)


def profile_detail(request, username):
    """All profiles are public in v1."""
    user = get_object_or_404(User.objects.select_related("profile"), username=username)
    profile, _ = Profile.objects.get_or_create(user=user)
    user_posts = (
        Post.objects.filter(author=user)
        .select_related("author__profile")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .order_by("-created_at", "-pk")
    )
    page_obj = paginate(request, user_posts)
    is_owner = request.user.is_authenticated and request.user.pk == user.pk
    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": user,
            "profile": profile,
            "page_obj": page_obj,
            "posts": attach_like_state(page_obj.object_list, request.user),
            "is_owner": is_owner,
            "following": is_following(request.user, user),
            "followers_count": follower_count(user),
            "following_count": following_count(user),
        },
    )


@login_required
def profile_edit(request):
    """Only the authenticated user may edit their own profile."""
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if profile.user_id != request.user.pk:
        raise PermissionDenied

    old_avatar = profile.avatar if profile.avatar else None
    old_avatar_name = old_avatar.name if old_avatar else None

    if request.method == "POST":
        form = ProfileEditForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            updated_profile = form.save()
            if old_avatar_name and old_avatar_name != updated_profile.avatar.name:
                transaction.on_commit(lambda: delete_avatar_file(old_avatar))
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile_detail", username=request.user.username)
    else:
        form = ProfileEditForm(instance=profile)

    return render(
        request,
        "accounts/profile_edit.html",
        {"form": form, "profile": profile},
    )
