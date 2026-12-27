"""Post model with likes and comments (Phase 5)."""

from django.conf import settings
from django.db import models
from django.urls import reverse


def post_upload_path(instance, filename):
    """Store post photos under a date folder with an unpredictable WebP filename."""
    import uuid
    from django.utils import timezone
    now = timezone.now()
    return f"posts/{now:%Y/%m}/{uuid.uuid4().hex}.webp"


class Post(models.Model):
    """A public photo post; captions are optional, a photo is required."""

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts"
    )
    caption = models.TextField(max_length=2200, blank=True)
    image = models.ImageField(upload_to=post_upload_path)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["author", "-created_at"], name="post_author_created_idx"),
        ]

    def __str__(self):
        return f"Post #{self.pk} by {self.author.username}"

    def get_absolute_url(self):
        return reverse("posts:detail", kwargs={"pk": self.pk})


class PostLike(models.Model):
    """A like given by a user to a post."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="likes"
    )
    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="likes"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"], name="unique_post_like"
            ),
        ]
        indexes = [
            models.Index(fields=["post", "-created_at"], name="post_like_post_idx"),
            models.Index(fields=["user"], name="post_like_user_idx"),
        ]

    def __str__(self):
        return f"Like by {self.user.username} on post {self.post.pk}"


class SavedPost(models.Model):
    """A private bookmark of a post for one user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_posts"
    )
    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="saves"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"], name="unique_saved_post"
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="saved_post_user_idx"),
            models.Index(fields=["post"], name="saved_post_post_idx"),
        ]

    def __str__(self):
        return f"{self.user.username} saved post {self.post_id}"


class Comment(models.Model):
    """A comment on a post."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments"
    )
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Comment by {self.author.username} on post {self.post.pk}"
