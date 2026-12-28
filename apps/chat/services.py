"""Conversation creation, messaging, read receipts, inbox and unread queries."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.chat.models import Conversation, Message
from apps.social.models import Follow

User = get_user_model()
MAX_MESSAGE_LENGTH = 2000
INBOX_LIMIT = 30


def ordered_pair(user_a, user_b):
    """Return two users ordered by primary key for the unique pair constraint."""
    if user_a.pk == user_b.pk:
        raise ValueError("You cannot start a conversation with yourself.")
    return (user_a, user_b) if user_a.pk < user_b.pk else (user_b, user_a)


def get_or_create_conversation(user, other):
    """Return the canonical conversation between *user* and *other*."""
    first, second = ordered_pair(user, other)
    with transaction.atomic():
        conversation, _ = Conversation.objects.get_or_create(
            user_a=first, user_b=second
        )
    return conversation


def require_participant(conversation, user):
    """Raise PermissionDenied unless *user* belongs to *conversation*."""
    if not conversation.is_participant(user):
        raise PermissionDenied("You are not part of this conversation.")
    return conversation


def send_message(conversation, sender, text, post=None):
    """Validate and persist a message; bumps the conversation's updated_at."""
    require_participant(conversation, sender)
    text = (text or "").strip()
    if post is not None and not text:
        text = "Shared a post"
    if not text:
        raise ValueError("Write a message before sending.")
    if len(text) > MAX_MESSAGE_LENGTH:
        raise ValueError(f"Messages can be at most {MAX_MESSAGE_LENGTH} characters.")
    with transaction.atomic():
        message = Message.objects.create(
            conversation=conversation, sender=sender, text=text, post=post
        )
        Conversation.objects.filter(pk=conversation.pk).update(
            updated_at=timezone.now()
        )
    return message


def send_post_message(conversation, sender, post, note=""):
    """Share a public post into a conversation as a rich message."""
    return send_message(conversation, sender, note, post=post)


def mark_messages_read(conversation, reader):
    """Mark messages from the other participant as read."""
    return Message.objects.filter(
        conversation=conversation, read_at__isnull=True
    ).exclude(sender=reader).update(read_at=timezone.now())


def unread_message_count(user):
    """Total unread messages across the user's conversations (one query)."""
    if not user.is_authenticated:
        return 0
    return (
        Message.objects.filter(
            Q(conversation__user_a=user) | Q(conversation__user_b=user),
            read_at__isnull=True,
        )
        .exclude(sender=user)
        .count()
    )


def inbox_conversations(user):
    """Return bounded inbox rows with other user, last message, and unread count.

    Executes a constant number of queries regardless of thread length.
    """
    conversations = list(
        Conversation.objects.filter(Q(user_a=user) | Q(user_b=user))
        .select_related("user_a__profile", "user_b__profile")
        .order_by("-updated_at", "-pk")[:INBOX_LIMIT]
    )
    if not conversations:
        return []

    ids = [conversation.pk for conversation in conversations]
    last_messages = {}
    for message in Message.objects.filter(conversation_id__in=ids).select_related(
        "sender__profile"
    ).order_by("pk"):
        last_messages[message.conversation_id] = message

    unread_counts = dict(
        Message.objects.filter(conversation_id__in=ids, read_at__isnull=True)
        .exclude(sender=user)
        .values("conversation_id")
        .annotate(count=Count("pk"))
        .values_list("conversation_id", "count")
    )

    return [
        {
            "conversation": conversation,
            "other_user": conversation.other_user(user),
            "last_message": last_messages.get(conversation.pk),
            "unread_count": unread_counts.get(conversation.pk, 0),
        }
        for conversation in conversations
    ]


def chat_contacts(user):
    """People the user follows or who follow them, plus recent conversation partners."""
    following_ids = Follow.objects.filter(follower=user).values("following_id")
    follower_ids = Follow.objects.filter(following=user).values("follower_id")
    return (
        User.objects.filter(Q(pk__in=following_ids) | Q(pk__in=follower_ids))
        .exclude(pk=user.pk)
        .select_related("profile")
        .order_by("username")[:20]
    )


def post_share_payload(post):
    """Compact JSON-safe preview of a shared post."""
    if post is None:
        return None
    return {
        "id": post.pk,
        "author": post.author.username,
        "caption": post.caption,
        "image_url": post.image.url if post.image else "",
        "video_url": post.video.url if post.video else "",
        "is_reel": post.is_reel,
        "url": post.get_absolute_url(),
    }


def message_payload(message, viewer):
    """JSON-safe representation of one message for polling."""
    payload = {
        "id": message.pk,
        "sender": message.sender.username,
        "text": message.text,
        "created_at": message.created_at.isoformat(),
        "is_mine": message.sender_id == viewer.pk,
    }
    if message.post_id:
        payload["post"] = post_share_payload(message.post)
    return payload
