"""Direct 1:1 conversations and text messages (HTTP-polled, no WebSockets)."""

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, F, Index, Q, UniqueConstraint
from django.urls import reverse


class Conversation(models.Model):
    """One canonical conversation between two distinct users."""

    user_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_conversations_a",
    )
    user_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_conversations_b",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [
            CheckConstraint(
                condition=Q(user_a_id__lt=F("user_b_id")),
                name="chat_ordered_participants",
            ),
            UniqueConstraint(
                fields=["user_a", "user_b"], name="uniq_chat_pair"
            ),
        ]
        indexes = [
            Index(fields=["user_a", "-updated_at"], name="chat_a_updated_idx"),
            Index(fields=["user_b", "-updated_at"], name="chat_b_updated_idx"),
        ]

    def is_participant(self, user):
        return user.is_authenticated and user.pk in (self.user_a_id, self.user_b_id)

    def other_user(self, user):
        if user.pk == self.user_a_id:
            return self.user_b
        if user.pk == self.user_b_id:
            return self.user_a
        return None

    def get_absolute_url(self):
        return reverse("chat:thread", args=[self.pk])

    def __str__(self):
        return f"Chat between {self.user_a_id} and {self.user_b_id}"


class Message(models.Model):
    """A single text message in a conversation."""

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    text = models.CharField(max_length=2000)
    post = models.ForeignKey(
        "posts.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shared_messages",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            CheckConstraint(condition=~Q(text=""), name="chat_nonempty_message"),
        ]
        indexes = [
            Index(fields=["conversation", "id"], name="chat_conversation_id_idx"),
        ]

    @property
    def is_read(self):
        return self.read_at is not None

    def __str__(self):
        return f"Message {self.pk} in chat {self.conversation_id}"
