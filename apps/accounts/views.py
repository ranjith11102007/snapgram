"""Registration, authentication, and public profile views."""

from django.conf import settings as django_settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from apps.core.pagination import paginate
from apps.posts.models import Post, SavedPost
from apps.posts.services import attach_like_state, attach_saved_state
from apps.social.services import follower_count, following_count, is_following

from .forms import ProfileEditForm, RegistrationForm, SnapgramAuthenticationForm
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
    authentication_form = SnapgramAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(django_settings.SESSION_COOKIE_AGE)
        else:
            # End the session when the browser closes.
            self.request.session.set_expiry(0)
        return response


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


class SnapgramPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:settings")

    def form_valid(self, form):
        messages.success(self.request, "Your password has been updated.")
        return super().form_valid(form)


@login_required
def own_profile(request):
    return redirect("accounts:profile_detail", username=request.user.username)


def profile_detail(request, username):
    """All profiles are public in v1."""
    user = get_object_or_404(User.objects.select_related("profile"), username=username)
    profile, _ = Profile.objects.get_or_create(user=user)
    is_owner = request.user.is_authenticated and request.user.pk == user.pk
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
    posts = attach_saved_state(
        attach_like_state(page_obj.object_list, request.user), request.user
    )
    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": user,
            "profile": profile,
            "page_obj": page_obj,
            "posts": posts,
            "is_owner": is_owner,
            "active_tab": active_tab,
            "extra_query": "tab=saved" if active_tab == "saved" else "",
            "post_count": post_count,
            "saved_count": saved_count,
            "following": is_following(request.user, user),
            "followers_count": follower_count(user),
            "following_count": following_count(user),
        },
    )


@login_required
def saved_posts(request):
    """The authenticated user's private saved-post collection."""
    saved_posts_qs = (
        Post.objects.filter(saves__user=request.user)
        .select_related("author__profile")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .order_by("-saves__created_at", "-pk")
    )
    page_obj = paginate(request, saved_posts_qs)
    posts = attach_saved_state(
        attach_like_state(page_obj.object_list, request.user), request.user
    )
    return render(
        request,
        "posts/saved.html",
        {"page_obj": page_obj, "posts": posts},
    )


@login_required
def settings(request):
    """Account center with working profile, appearance, and security links."""
    profile, _ = Profile.objects.get_or_create(user=request.user)
    saved_count = SavedPost.objects.filter(user=request.user).count()
    return render(
        request,
        "accounts/settings.html",
        {"profile": profile, "saved_count": saved_count},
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
