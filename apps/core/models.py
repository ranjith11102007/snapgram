"""Moderation reports submitted by signed-in users."""

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, Q


class ContentReport(models.Model):
    """A user-submitted abuse report for a member or a post.

    At least one of ``reported_user`` or ``post`` must be present. Reports are
    reviewed by staff in Django admin; deleting the reported content keeps the
    report history intact with a null target.
    """

    class Reason(models.TextChoices):
        SPAM = "spam", "Spam or misleading"
        HARASSMENT = "harassment", "Harassment or bullying"
        NUDITY = "nudity", "Nudity or sexual content"
        VIOLENCE = "violence", "Violence or dangerous content"
        HATE = "hate", "Hate speech"
        IMPERSONATION = "impersonation", "Fake account or impersonation"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        REVIEWING = "reviewing", "Reviewing"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="content_reports",
    )
    reported_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports_about",
    )
    post = models.ForeignKey(
        "posts.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_content_reports",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            CheckConstraint(
                condition=Q(reported_user__isnull=False) | Q(post__isnull=False),
                name="report_has_target",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="report_status_created_idx",
            ),
            models.Index(
                fields=["reported_user", "-created_at"],
                name="report_user_created_idx",
            ),
        ]

    def __str__(self):
        target = (
            f"post #{self.post_id}"
            if self.post_id
            else f"@{self.reported_user.username}"
            if self.reported_user_id
            else "deleted target"
        )
        return f"{self.get_reason_display()} report on {target}"

    @property
    def target_url(self):
        """Public URL for the reported target, or None when it was deleted."""
        if self.post_id and self.post is not None:
            return self.post.get_absolute_url()
        if self.reported_user_id and self.reported_user is not None:
            return self.reported_user.get_absolute_url()
        return None
