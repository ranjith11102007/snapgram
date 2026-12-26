"""Custom user model and public user profile."""

from django.contrib.auth.models import AbstractUser
from django.db import models

from .services import avatar_upload_path


class User(AbstractUser):
    email = models.EmailField(unique=True)

    REQUIRED_FIELDS = ["email"]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username

    def get_absolute_url(self):
        from django.urls import reverse

        return reverse("accounts:profile_detail", kwargs={"username": self.username})


class Profile(models.Model):
    """Public profile details; all profiles are public in v1."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="profile"
    )
    display_name = models.CharField(max_length=80, blank=True)
    bio = models.TextField(max_length=300, blank=True)
    avatar = models.ImageField(upload_to=avatar_upload_path, blank=True, null=True)
    website = models.URLField(max_length=200, blank=True)
    location = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user.username}"

    @property
    def public_name(self):
        return self.display_name.strip() or self.user.username

    @property
    def initials(self):
        name = self.public_name
        parts = name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return name[:2].upper()
