"""In-app notifications (Phase 6)."""

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, F, Index, Q, UniqueConstraint


class Notification(models.Model):
    """An in-app notification about another user's activity.

    Notification history is preserved when likes are removed, comments are
    deleted, or follows are undone; only the related post/comment link is
    cleared if the underlying content is deleted.
    """

    class Type(models.TextChoices):
        FOLLOW = "follow", "Follow"
        LIKE = "like", "Like"
        COMMENT = "comment", "Comment"
        STORY_LIKE = "story_like", "Story like"
        STORY_MENTION = "story_mention", "Story mention"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="acted_notifications",
    )
    notification_type = models.CharField(max_length=20, choices=Type.choices)
    post = models.ForeignKey(
        "posts.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    comment = models.ForeignKey(
        "posts.Comment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    story = models.ForeignKey(
        "stories.Story",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            CheckConstraint(
                condition=~Q(recipient=F("actor")),
                name="no_self_notification",
            ),
            UniqueConstraint(
                fields=["recipient", "actor", "notification_type"],
                condition=Q(notification_type="follow")
                & Q(post__isnull=True)
                & Q(comment__isnull=True)
                & Q(story__isnull=True),
                name="uniq_follow_notification",
            ),
            UniqueConstraint(
                fields=["recipient", "actor", "notification_type", "post"],
                condition=Q(notification_type="like") & Q(post__isnull=False),
                name="uniq_like_notification",
            ),
            UniqueConstraint(
                fields=[
                    "recipient",
                    "actor",
                    "notification_type",
                    "post",
                    "comment",
                ],
                condition=Q(notification_type="comment")
                & Q(post__isnull=False)
                & Q(comment__isnull=False),
                name="uniq_comment_notification",
            ),
            UniqueConstraint(
                fields=["recipient", "actor", "notification_type", "story"],
                condition=Q(notification_type="story_like")
                & Q(story__isnull=False),
                name="uniq_story_like_notification",
            ),
            UniqueConstraint(
                fields=["recipient", "actor", "notification_type", "story"],
                condition=Q(notification_type="story_mention")
                & Q(story__isnull=False),
                name="uniq_story_mention_notification",
            ),
        ]
        indexes = [
            Index(
                fields=["recipient", "is_read", "-created_at"],
                name="notif_recip_read_created_idx",
            ),
            Index(
                fields=["recipient", "-created_at"],
                name="notif_recipient_created_idx",
            ),
            Index(
                fields=["actor", "-created_at"],
                name="notif_actor_created_idx",
            ),
        ]

    def __str__(self):
        return f"{self.actor.username} {self.notification_type} -> {self.recipient.username}"

    @property
    def target_url(self):
        """URL of the relevant profile, post, or story."""
        if self.story_id is not None:
            return self.story.get_absolute_url()
        if self.notification_type == self.Type.FOLLOW or self.post_id is None:
            return self.actor.get_absolute_url()
        return self.post.get_absolute_url()
