"""Keep every user linked to exactly one Profile and clean up stored avatars."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Profile, User
from .services import delete_avatar_file


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)


@receiver(post_delete, sender=Profile)
def remove_avatar_on_profile_delete(sender, instance, **kwargs):
    delete_avatar_file(instance.avatar)
