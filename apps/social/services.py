"""Follow/unfollow helpers with database constraints and idempotent toggle."""

from django.db import transaction
from django.contrib.auth import get_user_model

from apps.notifications.services import notify_follow
from apps.social.models import Follow

User = get_user_model()


def follow_user(follower, following):
    """Create a follow record if one does not already exist.

    Returns (Follow object, bool created).
    Raises ValueError if follower == following (self-follow guard).
    """
    if follower.pk == following.pk:
        raise ValueError("Users cannot follow themselves.")
    with transaction.atomic():
        obj, created = Follow.objects.get_or_create(
            follower=follower,
            following=following,
        )
        if created:
            notify_follow(follower, following)
    return obj, created


def unfollow_user(follower, following):
    """Delete a follow record if one exists.

    Returns (int deleted_count, ) — number of rows deleted.
    """
    with transaction.atomic():
        deleted, _ = Follow.objects.filter(
            follower=follower,
            following=following,
        ).delete()
    return deleted


def is_following(follower, following):
    """Return True if follower follows following, False otherwise."""
    if not follower.is_authenticated:
        return False
    return Follow.objects.filter(
        follower=follower,
        following=following,
    ).exists()


def follower_count(user):
    """Return the number of followers a user has."""
    return Follow.objects.filter(following=user).count()


def following_count(user):
    """Return the number of users a user follows."""
    return Follow.objects.filter(follower=user).count()


def follows_query(user):
    """Return a queryset of users that *user* follows, newest first."""
    return User.objects.filter(
        following_relations__following=user
    ).distinct().order_by("-following_relations__created_at")


def followers_query(user):
    """Return a queryset of users who follow *user*, newest first."""
    # Use direct Follow query for reliability
    follower_ids = Follow.objects.filter(following=user).values_list('follower', flat=True).distinct()
    return User.objects.filter(pk__in=follower_ids).order_by("-pk")