"""Follow model and relationship queries (Phase 4)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q, UniqueConstraint, CheckConstraint, Index


class Follow(models.Model):
    """A user following another user.

    All profiles are public in v1; follows are immediate (no pending state).
    A user cannot follow themselves, and duplicate follow records are prevented
    by a database-level UniqueConstraint.
    """

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_relations",
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="follower_relations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["follower", "following"], name="uniq_follow_pair"
            ),
            CheckConstraint(
                condition=~Q(follower=F("following")),
                name="no_self_follow",
            ),
        ]
        indexes = [
            Index(fields=["follower", "-created_at"], name="follow_follower_idx"),
            Index(fields=["following", "-created_at"], name="follow_following_idx"),
        ]

    def __str__(self):
        return f"{self.follower.username} follows {self.following.username}"
