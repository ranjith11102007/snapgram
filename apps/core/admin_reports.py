"""Read-only report summaries and CSV exports for the Django admin."""

import csv
import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.utils import timezone

from apps.chat.models import Conversation, Message
from apps.notifications.models import Notification
from apps.posts.models import Comment, Post, PostLike
from apps.social.models import Follow
from apps.stories.models import Story

# (key, title, description, csv filename)
REPORTS = (
    (
        "users",
        "Users",
        "Accounts and staff flags. Password hashes are never exported.",
        "snapgram-users.csv",
    ),
    (
        "posts",
        "Posts",
        "Photo and reel posts with like and comment totals.",
        "snapgram-posts.csv",
    ),
    (
        "comments",
        "Comments",
        "Comments linked to their post and author.",
        "snapgram-comments.csv",
    ),
    (
        "likes",
        "Likes",
        "Post likes, including self-likes, with user and post IDs.",
        "snapgram-likes.csv",
    ),
    (
        "follows",
        "Follows",
        "Follower to followed-user relationships.",
        "snapgram-follows.csv",
    ),
    (
        "stories",
        "Stories",
        "Stories with expiry and item counts.",
        "snapgram-stories.csv",
    ),
    (
        "notifications",
        "Notifications",
        "In-app notifications and their read state.",
        "snapgram-notifications.csv",
    ),
    (
        "chats",
        "Chats",
        "Conversations with participant names and message totals (no message text).",
        "snapgram-chats.csv",
    ),
)

def _safe_cell(value):
    """Neutralise spreadsheet formulas in text cells from user input."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def build_report_overview():
    """Return summary cards for the admin reports page."""
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    User = get_user_model()

    users = User.objects.all()
    posts = Post.objects.all()
    comments = Comment.objects.all()
    likes = PostLike.objects.all()
    follows = Follow.objects.all()
    stories = Story.objects.all()
    notifications = Notification.objects.all()
    conversations = Conversation.objects.all()
    messages = Message.objects.all()

    summaries = {
        "users": (
            users.count(),
            f"{users.filter(is_active=True).count()} active · "
            f"{users.filter(is_staff=True).count()} staff · "
            f"{users.filter(date_joined__gte=week_ago).count()} joined in 7 days",
        ),
        "posts": (
            posts.count(),
            f"{likes.count()} likes · {comments.count()} comments",
        ),
        "comments": (
            comments.count(),
            f"{comments.filter(created_at__gte=week_ago).count()} in the last 7 days",
        ),
        "likes": (
            likes.count(),
            f"{likes.filter(created_at__gte=week_ago).count()} in the last 7 days",
        ),
        "follows": (
            follows.count(),
            f"{follows.filter(created_at__gte=week_ago).count()} in the last 7 days",
        ),
        "stories": (
            stories.count(),
            f"{stories.filter(expires_at__gt=now).count()} active · "
            f"{stories.filter(expires_at__lte=now).count()} expired",
        ),
        "notifications": (
            notifications.count(),
            f"{notifications.filter(is_read=False).count()} unread",
        ),
        "chats": (
            conversations.count(),
            f"{messages.count()} messages · "
            f"{messages.filter(read_at__isnull=True).count()} unread",
        ),
    }

    overview = []
    for key, title, description, filename in REPORTS:
        count, detail = summaries[key]
        overview.append(
            {
                "key": key,
                "title": title,
                "description": description,
                "filename": filename,
                "count": count,
                "detail": detail,
            }
        )
    return overview


def _users_rows():
    rows = (
        get_user_model()
        .objects.order_by("id")
        .values_list(
            "id",
            "username",
            "email",
            "is_active",
            "is_staff",
            "is_superuser",
            "date_joined",
            "last_login",
        )
    )
    yield from rows


def _posts_rows():
    rows = (
        Post.objects.select_related("author")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("id")
        .values_list(
            "id",
            "author__username",
            "caption",
            "created_at",
            "updated_at",
            "like_total",
            "comment_total",
        )
    )
    yield from rows


def _comments_rows():
    rows = (
        Comment.objects.select_related("post__author", "author")
        .order_by("id")
        .values_list(
            "id",
            "post_id",
            "post__author__username",
            "author__username",
            "text",
            "created_at",
            "updated_at",
        )
    )
    yield from rows


def _likes_rows():
    rows = (
        PostLike.objects.select_related("user", "post")
        .order_by("id")
        .values_list("id", "user__username", "post_id", "created_at")
    )
    yield from rows


def _follows_rows():
    rows = (
        Follow.objects.select_related("follower", "following")
        .order_by("id")
        .values_list("id", "follower__username", "following__username", "created_at")
    )
    yield from rows


def _stories_rows():
    now = timezone.now()
    stories = (
        Story.objects.select_related("author")
        .annotate(item_total=Count("items", distinct=True))
        .order_by("id")
    )
    for story in stories:
        yield (
            story.pk,
            story.author.username,
            story.created_at,
            story.expires_at,
            story.expires_at > now,
            story.item_total,
        )


def _notifications_rows():
    rows = (
        Notification.objects.select_related("recipient", "actor")
        .order_by("id")
        .values_list(
            "id",
            "recipient__username",
            "actor__username",
            "notification_type",
            "post_id",
            "comment_id",
            "is_read",
            "created_at",
            "read_at",
        )
    )
    yield from rows


def _chats_rows():
    rows = (
        Conversation.objects.select_related("user_a", "user_b")
        .annotate(message_total=Count("messages", distinct=True))
        .order_by("id")
        .values_list(
            "id",
            "user_a__username",
            "user_b__username",
            "message_total",
            "created_at",
            "updated_at",
        )
    )
    yield from rows


REPORT_EXPORTS = {
    "users": (
        (
            "id",
            "username",
            "email",
            "is_active",
            "is_staff",
            "is_superuser",
            "date_joined",
            "last_login",
        ),
        _users_rows,
    ),
    "posts": (
        (
            "id",
            "author",
            "caption",
            "created_at",
            "updated_at",
            "like_count",
            "comment_count",
        ),
        _posts_rows,
    ),
    "comments": (
        (
            "id",
            "post_id",
            "post_author",
            "author",
            "text",
            "created_at",
            "updated_at",
        ),
        _comments_rows,
    ),
    "likes": (
        ("id", "user", "post_id", "created_at"),
        _likes_rows,
    ),
    "follows": (
        ("id", "follower", "following", "created_at"),
        _follows_rows,
    ),
    "stories": (
        ("id", "author", "created_at", "expires_at", "is_active", "item_count"),
        _stories_rows,
    ),
    "notifications": (
        (
            "id",
            "recipient",
            "actor",
            "notification_type",
            "post_id",
            "comment_id",
            "is_read",
            "created_at",
            "read_at",
        ),
        _notifications_rows,
    ),
    "chats": (
        (
            "id",
            "user_a",
            "user_b",
            "message_count",
            "created_at",
            "updated_at",
        ),
        _chats_rows,
    ),
}


def export_report_csv(key):
    """Return CSV text for a report key, or None for an unknown key."""
    export = REPORT_EXPORTS.get(key)
    if export is None:
        return None
    headers, rows = export
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    for row in rows():
        writer.writerow([_safe_cell(value) for value in row])
    return buffer.getvalue()
