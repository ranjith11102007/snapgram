"""Ephemeral 24-hour photo stories, views, reactions, and replies."""

from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, F, Index, Q, UniqueConstraint
from django.urls import reverse
from django.utils import timezone


STORY_LIFETIME = timedelta(hours=24)


def story_upload_path(instance, filename):
    """Store story photos with unpredictable WebP names under a date folder."""
    del instance, filename
    now = timezone.now()
    return f"stories/{now:%Y/%m}/{uuid4().hex}.webp"


class Story(models.Model):
    """A 24-hour story owned by one user, made of one or more photo items."""

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="stories",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            CheckConstraint(
                condition=Q(expires_at__gt=F("created_at")),
                name="story_expires_after_created",
            ),
        ]
        indexes = [
            models.Index(fields=["author", "-created_at"], name="story_author_created_idx"),
        ]

    @classmethod
    def new_expiry(cls):
        return timezone.now() + STORY_LIFETIME

    @property
    def is_active(self):
        return self.expires_at > timezone.now()

    def get_absolute_url(self):
        return reverse("stories:view", args=[self.pk])

    def __str__(self):
        return f"Story by {self.author_id} (expires {self.expires_at:%Y-%m-%d %H:%M})"


class StoryItem(models.Model):
    """A single validated photo in a story."""

    story = models.ForeignKey(
        Story, on_delete=models.CASCADE, related_name="items"
    )
    image = models.ImageField(upload_to=story_upload_path)
    caption = models.CharField(max_length=300, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "pk"]


class StoryView(models.Model):
    """Records that a user has viewed a story (drives seen/unseen rings)."""

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="views")
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_views"
    )
    viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-viewed_at"]
        constraints = [
            UniqueConstraint(fields=["story", "viewer"], name="uniq_story_viewer"),
        ]


class StoryReaction(models.Model):
    """One emoji reaction per user per story."""

    ALLOWED_EMOJIS = ("❤️", "🔥", "😂", "😮", "👏", "😍")

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="reactions")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_reactions"
    )
    emoji = models.CharField(max_length=8)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(fields=["story", "actor"], name="uniq_story_reaction"),
        ]


class StoryReply(models.Model):
    """A private direct reply to a story, visible only to the story owner."""

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="replies")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_replies"
    )
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
