"""Post photo validation, processing, and file lifecycle helpers."""

from uuid import uuid4

from django.utils import timezone

from apps.core.image_utils import (
    MAX_IMAGE_BYTES,
    delete_image_file,
    process_image,
)
from apps.core.video_utils import delete_video_file

from apps.notifications.services import notify_comment, notify_like
from apps.posts.models import Comment

MAX_POST_IMAGE_BYTES = MAX_IMAGE_BYTES
MAX_POST_IMAGE_SIDE = 1600


def post_upload_path(instance, filename):
    """Store post photos under a date folder with an unpredictable WebP filename."""
    del instance, filename
    now = timezone.now()
    return f"posts/{now:%Y/%m}/{uuid4().hex}.webp"


def process_post_image(uploaded_file):
    """Validate and downscale a post image to at most 1600px, as clean WebP."""
    return process_image(uploaded_file, max_side=MAX_POST_IMAGE_SIDE)


def delete_post_image(image_field):
    """Safely remove a stored post image."""
    delete_image_file(image_field)


def delete_post_video(video_field):
    """Safely remove a stored reel video."""
    delete_video_file(video_field)


# --- Like helpers ---

from .models import Post, PostLike, SavedPost


def like_post(user, post):
    """Create a like if one does not already exist.

    Returns (PostLike object, bool created). Users may like their own posts;
    self-likes count normally but never create a self-notification.
    """
    like, created = PostLike.objects.get_or_create(user=user, post=post)
    if created:
        notify_like(user, post)
    return like, created


def unlike_post(user, post):
    """Delete a like if one exists.

    Returns (int deleted_count, ).
    """
    deleted, _ = PostLike.objects.filter(user=user, post=post).delete()
    return deleted


def is_liked(user, post):
    """Return True if user liked post, False otherwise."""
    if not user.is_authenticated:
        return False
    return PostLike.objects.filter(user=user, post=post).exists()


def attach_like_state(posts, user):
    """Attach user_liked to each post using one query for the whole page.

    Callers should annotate `like_count=Count("likes")` on the queryset so the
    card template can display counts without per-post queries.
    """
    post_list = list(posts)
    if not post_list:
        return post_list
    liked_ids = set()
    if user.is_authenticated:
        liked_ids = set(
            PostLike.objects.filter(
                user=user, post_id__in=[post.pk for post in post_list]
            ).values_list("post_id", flat=True)
        )
    for post in post_list:
        post.user_liked = post.pk in liked_ids
    return post_list


# --- Saved posts ---


def save_post(user, post):
    """Bookmark a post for *user*; returns (SavedPost, created)."""
    return SavedPost.objects.get_or_create(user=user, post=post)


def unsave_post(user, post):
    """Remove *user*'s bookmark for *post*; returns deleted row count."""
    deleted, _ = SavedPost.objects.filter(user=user, post=post).delete()
    return deleted


def is_saved(user, post):
    """Return True if *user* has bookmarked *post*."""
    if not user.is_authenticated:
        return False
    return SavedPost.objects.filter(user=user, post=post).exists()


def attach_saved_state(posts, user):
    """Attach user_saved to each post using one query for the whole page."""
    post_list = list(posts)
    if not post_list:
        return post_list
    saved_ids = set()
    if user.is_authenticated:
        saved_ids = set(
            SavedPost.objects.filter(
                user=user, post_id__in=[post.pk for post in post_list]
            ).values_list("post_id", flat=True)
        )
    for post in post_list:
        post.user_saved = post.pk in saved_ids
    return post_list


# --- Comment helpers ---

from django.core.exceptions import ValidationError as DjangoValidationError


def create_comment(user, post, text):
    """Create a comment if valid.

    Returns (Comment object, bool created).
    """
    text = text.strip()
    if not text:
        return None, False
    if len(text) > 1000:
        raise DjangoValidationError("Comment is too long (max 1000 characters).")
    comment = Comment.objects.create(author=user, post=post, text=text)
    notify_comment(user, post, comment)
    return comment, True


def edit_comment(comment, new_text, user):
    """Edit a comment if the author matches.

    Returns (Comment object, bool changed).
    """
    if comment.author_id != user.pk:
        return comment, False
    new_text = new_text.strip()
    if not new_text:
        return comment, False
    comment.text = new_text
    comment.save(update_fields=["text", "updated_at"])
    return comment, True


def delete_comment(comment, user):
    """Delete a comment if the author matches."""
    if comment.author_id != user.pk:
        return False
    comment.delete()
    return True


def get_comment(comment_id):
    """Get a comment by id."""
    try:
        return Comment.objects.get(pk=comment_id)
    except Comment.DoesNotExist:
        return None
