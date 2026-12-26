"""Expose the unread notification count to the navigation bar."""

from .services import unread_notification_count


def unread_notifications(request):
    """Return the current user's unread count, cached for this request."""
    if not request.user.is_authenticated:
        return {"unread_notification_count": 0}
    if not hasattr(request, "_unread_notification_count"):
        request._unread_notification_count = unread_notification_count(request.user)
    return {"unread_notification_count": request._unread_notification_count}
