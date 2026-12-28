"""Post creation, detail, editing, and deletion views."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.video_utils import MAX_VIDEO_BYTES
from apps.social.services import is_following

from .forms import PostEditForm, PostForm, ReelEditForm, ReelForm
from .models import Comment, Post
from .services import (
    attach_like_state,
    attach_saved_state,
    delete_post_image,
    delete_post_video,
    like_post,
    unlike_post,
    is_liked,
    is_saved,
    save_post,
    unsave_post,
    create_comment,
    edit_comment,
    delete_comment,
)


def _get_owned_post(user, pk):
    post = get_object_or_404(Post.objects.select_related("author__profile"), pk=pk)
    if post.author_id != user.pk:
        raise PermissionDenied("You can only modify your own posts.")
    return post


REEL_ORDERING = ("-created_at", "-pk")


def _reel_queryset():
    """Reels with counts and comments the viewer needs."""
    return (
        Post.objects.exclude(video="")
        .select_related("author__profile")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .prefetch_related(
            Prefetch(
                "comments",
                queryset=Comment.objects.select_related("author__profile").order_by(
                    "created_at", "pk"
                ),
            )
        )
    )


def _reel_neighbors(reel):
    """Return (newer, older) adjacent reels in newest-first order."""
    ordered = Post.objects.exclude(video="")
    newer = (
        ordered.filter(
            Q(created_at__gt=reel.created_at)
            | Q(created_at=reel.created_at, pk__gt=reel.pk)
        )
        .order_by("created_at", "pk")
        .first()
    )
    older = (
        ordered.filter(
            Q(created_at__lt=reel.created_at)
            | Q(created_at=reel.created_at, pk__lt=reel.pk)
        )
        .order_by("-created_at", "-pk")
        .first()
    )
    return newer, older


def _render_reel_viewer(request, reel):
    """Render one reel in the immersive viewer with navigation state."""
    reel = attach_like_state([reel], request.user)[0]
    reel = attach_saved_state([reel], request.user)[0]
    newer_reel, older_reel = _reel_neighbors(reel)
    is_reel_owner = (
        request.user.is_authenticated and request.user.pk == reel.author_id
    )
    following_author = (
        is_following(request.user, reel.author)
        if request.user.is_authenticated and not is_reel_owner
        else False
    )
    context = {
        "reel": reel,
        "newer_reel": newer_reel,
        "older_reel": older_reel,
        "is_reel_owner": is_reel_owner,
        "following_author": following_author,
    }
    if request.GET.get("viewer") == "1":
        return render(request, "posts/_reel_card.html", context)
    return render(request, "posts/reels.html", context)


def reels_feed(request):
    """Public viewer for the newest reel uploaded to SNAPGRAM."""
    reel = _reel_queryset().order_by(*REEL_ORDERING).first()
    if reel is None:
        return render(request, "posts/reels.html", {"reel": None})
    return _render_reel_viewer(request, reel)


def reel_detail(request, pk):
    """Public viewer for a specific reel; photo posts are not reels."""
    reel = get_object_or_404(_reel_queryset(), pk=pk)
    return _render_reel_viewer(request, reel)


@login_required
def reel_create(request):
    wizard_step = "select"
    if request.method == "POST":
        form = ReelForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            messages.success(request, "Your reel has been published.")
            return redirect("reels:detail", pk=post.pk)
        wizard_step = "select" if form.errors.get("video") else "details"
    else:
        form = ReelForm()

    return render(
        request,
        "posts/reel_form.html",
        {
            "form": form,
            "is_edit": False,
            "wizard_step": wizard_step,
            "max_video_bytes": MAX_VIDEO_BYTES,
            "max_caption_length": 2200,
        },
    )


@login_required
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            messages.success(request, "Your post has been published.")
            return redirect(post.get_absolute_url())
    else:
        form = PostForm()

    return render(request, "posts/post_form.html", {"form": form, "is_edit": False})


def post_detail(request, pk):
    """All posts are public in v1."""
    post = get_object_or_404(
        Post.objects.select_related("author__profile")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .prefetch_related(
            Prefetch(
                "comments",
                queryset=Comment.objects.select_related("author__profile").order_by(
                    "-created_at", "-pk"
                ),
            )
        ),
        pk=pk,
    )
    is_post_owner = request.user.is_authenticated and request.user.pk == post.author_id
    user_liked = is_liked(request.user, post) if request.user.is_authenticated else False
    like_count = post.like_count
    # The shared card partial reads these from the post object so feed, profile,
    # and detail views all render identical like state.
    post.user_liked = user_liked
    post.like_count = like_count
    post.user_saved = (
        is_saved(request.user, post) if request.user.is_authenticated else False
    )

    return render(
        request,
        "posts/post_detail.html",
        {
            "post": post,
            "is_post_owner": is_post_owner,
            "user_liked": user_liked,
            "like_count": like_count,
            "comment_count": post.comment_count,
        },
    )


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


@login_required
@require_POST
def toggle_like(request, pk):
    """POST: like or unlike a post.

    Explicit ``like`` and ``unlike`` actions are idempotent; without an action
    the current state is toggled. Browser form posts redirect back to the post,
    while JavaScript requests receive the new state and count as JSON.
    """
    post = get_object_or_404(Post, pk=pk)
    action = request.POST.get("action")
    liked_before = is_liked(request.user, post)

    if action == "like" or (action not in {"unlike", "like"} and not liked_before):
        like_post(request.user, post)
        liked = True
        message = "You liked this post."
    else:
        unlike_post(request.user, post)
        liked = False
        message = "You unliked this post."

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "post_id": post.pk,
                "liked": liked,
                "like_count": post.likes.count(),
                "action": "unlike" if liked else "like",
            }
        )

    messages.success(request, message)
    return redirect("posts:detail", pk=pk)


@login_required
@require_POST
def toggle_save(request, pk):
    """POST: bookmark or unbookmark a post for the current user."""
    post = get_object_or_404(Post, pk=pk)
    if is_saved(request.user, post):
        unsave_post(request.user, post)
        saved = False
        messages.success(request, "Removed from saved posts.")
    else:
        save_post(request.user, post)
        saved = True
        messages.success(request, "Post saved.")
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "post_id": post.pk,
                "saved": saved,
                "action": "unsave" if saved else "save",
            }
        )
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("posts:detail", pk=pk)


def _comment_redirect(request, pk):
    """Return to the reel that submitted the form, or the post detail page."""
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("posts:detail", pk=pk)


def _comment_payload(request, comment, post):
    """JSON payload with freshly rendered comment markup for the reel viewer."""
    return {
        "comment": {
            "id": comment.pk,
            "html": render_to_string(
                "posts/_comment_item.html",
                {"comment": comment, "user": request.user},
                request=request,
            ),
        },
        "comment_count": Comment.objects.filter(post=post).count(),
    }


@login_required
@require_POST
def add_comment(request, pk):
    """POST: add a comment to a post."""
    post = get_object_or_404(Post, pk=pk)
    text = request.POST.get("text", "").strip()
    try:
        comment, created = create_comment(request.user, post, text)
    except DjangoValidationError:
        error = "Comment is too long (max 1000 characters)."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=400)
        messages.error(request, error)
        return _comment_redirect(request, pk)

    if not created:
        error = "Comment cannot be empty."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=400)
        messages.error(request, error)
        return _comment_redirect(request, pk)

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "message": "Your comment has been posted.",
                **_comment_payload(request, comment, post),
            },
            status=201,
        )
    messages.success(request, "Your comment has been posted.")
    return _comment_redirect(request, pk)


@login_required
@require_POST
def comment_edit(request, pk, comment_id):
    """POST: edit a comment (own only)."""
    post = get_object_or_404(Post, pk=pk)
    comment = get_object_or_404(
        Comment.objects.select_related("author__profile"),
        pk=comment_id,
        post_id=pk,
    )
    new_text = request.POST.get("text", "").strip()
    if not new_text:
        error = "Cannot update comment with empty text."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=400)
        messages.error(request, error)
        return _comment_redirect(request, pk)

    if comment.author_id != request.user.pk:
        error = "You can only edit your own comments."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=403)
        messages.error(request, error)
        return _comment_redirect(request, pk)

    comment, changed = edit_comment(comment, new_text, request.user)
    if not changed:
        error = "Cannot update comment with empty text."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=400)
        messages.error(request, error)
        return _comment_redirect(request, pk)

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "message": "Your comment has been updated.",
                **_comment_payload(request, comment, post),
            }
        )
    messages.success(request, "Your comment has been updated.")
    return _comment_redirect(request, pk)


@login_required
@require_POST
def comment_delete(request, pk, comment_id):
    """POST: delete a comment (own only)."""
    post = get_object_or_404(Post, pk=pk)
    comment = get_object_or_404(Comment, pk=comment_id, post_id=pk)
    success = delete_comment(comment, request.user)
    if success:
        if _wants_json(request):
            return JsonResponse(
                {
                    "ok": True,
                    "comment_id": comment_id,
                    "comment_count": Comment.objects.filter(post=post).count(),
                    "message": "Your comment has been deleted.",
                }
            )
        messages.success(request, "Your comment has been deleted.")
    else:
        error = "You can only delete your own comments."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=403)
        messages.error(request, error)

    return _comment_redirect(request, pk)


@login_required
def post_edit(request, pk):
    post = _get_owned_post(request.user, pk)
    if post.is_reel:
        original_caption = post.caption
        if request.method == "POST":
            form = ReelEditForm(request.POST, instance=post)
            if form.is_valid():
                updated_post = form.save()
                messages.success(request, "Your reel has been updated.")
                return redirect(updated_post.get_absolute_url())
        else:
            form = ReelEditForm(instance=post)
        return render(
            request,
            "posts/reel_form.html",
            {
                "form": form,
                "post": post,
                "is_edit": True,
                "initial_caption": original_caption,
                "max_video_bytes": MAX_VIDEO_BYTES,
                "max_caption_length": 2200,
            },
        )

    old_image = post.image if post.image else None
    old_image_name = old_image.name if old_image else None

    if request.method == "POST":
        form = PostEditForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            updated_post = form.save()
            if old_image_name and old_image_name != updated_post.image.name:
                transaction.on_commit(lambda: delete_post_image(old_image))
            messages.success(request, "Your post has been updated.")
            return redirect(updated_post.get_absolute_url())
    else:
        form = PostEditForm(instance=post)

    return render(
        request,
        "posts/post_form.html",
        {"form": form, "post": post, "is_edit": True},
    )


@login_required
def post_delete(request, pk):
    post = _get_owned_post(request.user, pk)

    if request.method == "POST":
        image = post.image if post.image else None
        video = post.video if post.video else None
        was_reel = post.is_reel
        author_username = post.author.username
        post.delete()
        transaction.on_commit(lambda: delete_post_image(image))
        transaction.on_commit(lambda: delete_post_video(video))
        messages.success(
            request,
            "Your reel has been deleted." if was_reel else "Your post has been deleted.",
        )
        return redirect(
            reverse("accounts:profile_detail", kwargs={"username": author_username})
        )

    return render(request, "posts/post_confirm_delete.html", {"post": post})
