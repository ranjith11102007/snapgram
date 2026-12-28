"""Notification creation and read-state helpers."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Notification


def create_notification(
    *, recipient, actor, notification_type, post=None, comment=None, story=None
):
    """Create a notification if the same action has not already been recorded.

    Never notifies users about their own actions. Returns (notification, created)
    or (None, False) for self-actions.
    """
    if recipient.pk == actor.pk:
        return None, False

    if notification_type == Notification.Type.FOLLOW:
        post = None
        comment = None
        story = None
    elif notification_type == Notification.Type.LIKE:
        if post is None:
            raise ValueError("Like notifications require a post.")
        comment = None
        story = None
    elif notification_type == Notification.Type.COMMENT:
        if post is None or comment is None:
            raise ValueError("Comment notifications require a post and comment.")
        story = None
    elif notification_type == Notification.Type.STORY_LIKE:
        if story is None:
            raise ValueError("Story like notifications require a story.")
        post = None
        comment = None
    elif notification_type == Notification.Type.STORY_MENTION:
        if story is None:
            raise ValueError("Story mention notifications require a story.")
        post = None
        comment = None
    else:
        raise ValueError(f"Unsupported notification type: {notification_type}")

    lookup = {
        "recipient": recipient,
        "actor": actor,
        "notification_type": notification_type,
        "post": post,
        "comment": comment,
        "story": story,
    }
    try:
        with transaction.atomic():
            return Notification.objects.get_or_create(**lookup)
    except IntegrityError:
        # Concurrent creation won the race; return the existing notification.
        return Notification.objects.filter(**lookup).first(), False


def notify_follow(actor, target):
    """Notify *target* that *actor* followed them."""
    return create_notification(
        recipient=target,
        actor=actor,
        notification_type=Notification.Type.FOLLOW,
    )


def notify_like(actor, post):
    """Notify the post author that *actor* liked their post."""
    if actor.pk == post.author_id:
        return None, False
    return create_notification(
        recipient=post.author,
        actor=actor,
        notification_type=Notification.Type.LIKE,
        post=post,
    )


def notify_comment(actor, post, comment):
    """Notify the post author that *actor* commented on their post."""
    if actor.pk == post.author_id:
        return None, False
    return create_notification(
        recipient=post.author,
        actor=actor,
        notification_type=Notification.Type.COMMENT,
        post=post,
        comment=comment,
    )


def notify_story_like(actor, story):
    """Notify the story author that *actor* liked their story."""
    if actor.pk == story.author_id:
        return None, False
    return create_notification(
        recipient=story.author,
        actor=actor,
        notification_type=Notification.Type.STORY_LIKE,
        story=story,
    )


def notify_story_mention(actor, story, recipient):
    """Notify a mentioned user about a story they appear in."""
    if recipient.pk == actor.pk:
        return None, False
    return create_notification(
        recipient=recipient,
        actor=actor,
        notification_type=Notification.Type.STORY_MENTION,
        story=story,
    )


def mark_notification_read(notification, user):
    """Mark a single notification as read, only for its recipient."""
    if notification.recipient_id != user.pk:
        return False
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save(update_fields=["is_read", "read_at"])
    return True


def mark_all_notifications_read(user):
    """Mark every unread notification for *user* as read; return the count."""
    return Notification.objects.filter(
        recipient=user, is_read=False
    ).update(is_read=True, read_at=timezone.now())


def unread_notification_count(user):
    """Return the number of unread notifications for *user*."""
    if not user.is_authenticated:
        return 0
    return Notification.objects.filter(recipient=user, is_read=False).count()
