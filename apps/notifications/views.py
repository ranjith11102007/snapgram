"""Paginated notification list and read-state actions."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .context_processors import unread_notifications
from .models import Notification
from .services import mark_all_notifications_read, mark_notification_read

NOTIFICATIONS_PER_PAGE = 10


@login_required
def notification_list(request):
    """Authenticated user's notifications, newest first and paginated."""
    notifications = (
        Notification.objects.filter(recipient=request.user)
        .select_related("actor__profile", "post", "comment", "story")
        .prefetch_related("story__items")
        .order_by("-created_at", "-pk")
    )
    page_obj = Paginator(notifications, NOTIFICATIONS_PER_PAGE).get_page(
        request.GET.get("page")
    )
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    for item in page_obj.object_list:
        day = timezone.localtime(item.created_at).date()
        if day == today:
            item.date_group = "Today"
        elif day == yesterday:
            item.date_group = "Yesterday"
        else:
            item.date_group = "Earlier"
    return render(
        request,
        "notifications/list.html",
        {
            "page_obj": page_obj,
            "notifications": page_obj.object_list,
            "unread_count": unread_notifications(request)["unread_notification_count"],
        },
    )


@login_required
@require_POST
def mark_read(request, pk):
    """POST: mark one of the current user's notifications as read."""
    notification = get_object_or_404(
        Notification, pk=pk, recipient=request.user
    )
    mark_notification_read(notification, request.user)
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect("notifications:list")


@login_required
@require_POST
def mark_all_read(request):
    """POST: mark all of the current user's notifications as read."""
    count = mark_all_notifications_read(request.user)
    if count:
        messages.success(request, f"Marked {count} notification(s) as read.")
    return redirect("notifications:list")
