"""Expose unread chat message count to the navigation bar."""

from .services import unread_message_count


def unread_chat_count(request):
    return {"chat_unread_count": unread_message_count(request.user)}
