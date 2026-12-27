"""Expose active unseen story count to the navigation bar."""

from .services import unviewed_story_count


def active_story_count(request):
    return {"active_story_count": unviewed_story_count(request.user)}
