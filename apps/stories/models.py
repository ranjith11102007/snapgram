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


def story_video_upload_path(instance, filename):
    """Store story videos with unpredictable names, preserving MP4/WebM."""
    del instance
    suffix = ""
    if filename:
        dot = filename.rfind(".")
        if dot != -1:
            suffix = filename[dot:].lower()
    if suffix not in (".mp4", ".webm"):
        suffix = ".mp4"
    now = timezone.now()
    return f"stories/{now:%Y/%m}/{uuid4().hex}{suffix}"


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
    """A single validated photo or short video in a story."""

    story = models.ForeignKey(
        Story, on_delete=models.CASCADE, related_name="items"
    )
    image = models.ImageField(upload_to=story_upload_path, blank=True)
    video = models.FileField(
        upload_to=story_video_upload_path, blank=True, default=""
    )
    trim_start_ms = models.PositiveIntegerField(default=0)
    trim_end_ms = models.PositiveIntegerField(default=0)
    caption = models.CharField(max_length=300, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            CheckConstraint(
                condition=(
                    (Q(image__gt="") & Q(video=""))
                    | (Q(image="") & Q(video__gt=""))
                ),
                name="story_item_single_media",
            ),
        ]

    @property
    def is_video(self):
        return bool(self.video)

    @property
    def video_type(self):
        """Return the MIME type for the stored story video."""
        name = (self.video.name or "").lower() if self.video else ""
        return "video/webm" if name.endswith(".webm") else "video/mp4"

    @property
    def media_url(self):
        return self.video.url if self.video else self.image.url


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


class StoryLike(models.Model):
    """A like given by a viewer to an active story."""

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_likes"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(fields=["story", "user"], name="uniq_story_like"),
        ]
        indexes = [
            models.Index(fields=["story"], name="story_like_story_idx"),
        ]

    def __str__(self):
        return f"Like by {self.user.username} on story {self.story_id}"


class StoryMention(models.Model):
    """A user mentioned when a story was created."""

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="mentions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_mentions"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            UniqueConstraint(fields=["story", "user"], name="uniq_story_mention"),
        ]

    def __str__(self):
        return f"@{self.user.username} mentioned in story {self.story_id}"
