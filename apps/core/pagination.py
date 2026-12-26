"""Shared pagination helper for feed and profile post lists."""

from django.core.paginator import Paginator

POSTS_PER_PAGE = 10


def paginate(request, queryset, per_page=POSTS_PER_PAGE):
    """Return the requested page, gracefully handling invalid page numbers."""
    return Paginator(queryset, per_page).get_page(request.GET.get("page"))
