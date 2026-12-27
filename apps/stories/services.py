"""Story creation, active-story queries, views, reactions, replies, and pruning."""

from django.db import transaction
from django.db.models import Count, Exists, OuterRef
from django.utils import timezone

from apps.core.image_utils import ImageValidationError, delete_image_file, process_image
from apps.stories.models import (
    STORY_LIFETIME,
    Story,
    StoryItem,
    StoryReaction,
    StoryReply,
    StoryView,
)

MAX_STORY_IMAGES = 3
MAX_STORY_SIDE = 1080


def active_story_queryset():
    """Stories that have not yet expired, with items and author profiles loaded."""
    return (
        Story.objects.filter(expires_at__gt=timezone.now())
        .select_related("author__profile")
        .prefetch_related("items")
        .annotate(
            items_count=Count("items", distinct=True),
            views_count=Count("views", distinct=True),
        )
        .order_by("created_at", "pk")
    )


def story_authors_for(user):
    """Group active stories by author with seen/unseen state in constant queries.

    Returns a list of dicts: {"user", "story", "unseen"}.
    """
    stories = list(active_story_queryset())
    if not stories:
        return []

    viewed_story_ids = set()
    if user.is_authenticated:
        viewed_story_ids = set(
            StoryView.objects.filter(viewer=user).values_list("story_id", flat=True)
        )

    by_author = {}
    for story in stories:
        author_id = story.author_id
        unseen = story.pk not in viewed_story_ids
        entry = by_author.get(author_id)
        if entry is None:
            by_author[author_id] = {
                "user": story.author,
                "story": story,
                "unseen": unseen,
            }
        else:
            if unseen:
                entry["unseen"] = True
            if story.created_at > entry["story"].created_at:
                entry["story"] = story

    entries = list(by_author.values())
    if user.is_authenticated:
        entries.sort(key=lambda item: (not item["unseen"], -item["story"].created_at.timestamp()))
    else:
        entries.sort(key=lambda item: -item["story"].created_at.timestamp())
    return entries


def create_story(author, images, caption=""):
    """Validate and store a new 24-hour photo story; returns the Story.

    Raises ImageValidationError or ValueError on invalid input.
    """
    images = [upload for upload in images if upload]
    if not images:
        raise ImageValidationError("Choose at least one photo for your story.")
    if len(images) > MAX_STORY_IMAGES:
        raise ValueError(f"A story can contain at most {MAX_STORY_IMAGES} photos.")

    processed = []
    for upload in images:
        processed.append(process_image(upload, max_side=MAX_STORY_SIDE, quality=85))

    with transaction.atomic():
        now = timezone.now()
        story = Story.objects.create(
            author=author, expires_at=now + STORY_LIFETIME
        )
        for index, content in enumerate(processed):
            item = StoryItem(story=story, caption=caption.strip(), position=index)
            item.image.save(f"story-{index}.webp", content, save=True)
    return story


def delete_story(story):
    """Delete a story and its image files from storage."""
    images = [item.image for item in story.items.all()]
    story.delete()
    for image_field in images:
        delete_image_file(image_field)


def record_view(story, viewer):
    """Mark a story as viewed by *viewer* (no-op for the story owner)."""
    if story.author_id == viewer.pk or not story.is_active:
        return False
    _, created = StoryView.objects.get_or_create(story=story, viewer=viewer)
    return created


def react_to_story(story, actor, emoji):
    """Set or replace the actor's reaction on an active story."""
    if not story.is_active:
        raise ValueError("This story has expired.")
    if emoji not in StoryReaction.ALLOWED_EMOJIS:
        raise ValueError("Unsupported reaction.")
    if story.author_id == actor.pk:
        raise ValueError("You cannot react to your own story.")
    reaction, _ = StoryReaction.objects.update_or_create(
        story=story, actor=actor, defaults={"emoji": emoji}
    )
    return reaction


def reply_to_story(story, actor, text):
    """Create a private reply to an active story; owners cannot reply to themselves."""
    text = (text or "").strip()
    if not story.is_active:
        raise ValueError("This story has expired.")
    if story.author_id == actor.pk:
        raise ValueError("You cannot reply to your own story.")
    if not text:
        raise ValueError("Write a reply before sending.")
    return StoryReply.objects.create(story=story, actor=actor, text=text)


def prune_expired_stories():
    """Remove expired stories and their stored images; returns the deleted count."""
    expired = list(
        Story.objects.filter(expires_at__lte=timezone.now()).prefetch_related("items")
    )
    if not expired:
        return 0
    images = [item.image for story in expired for item in story.items.all()]
    Story.objects.filter(pk__in=[story.pk for story in expired]).delete()
    for image_field in images:
        delete_image_file(image_field)
    return len(expired)


def unviewed_story_count(user):
    """Number of distinct active stories the user has not viewed yet."""
    if not user.is_authenticated:
        return 0
    viewed = StoryView.objects.filter(viewer=user, story_id=OuterRef("pk"))
    return (
        Story.objects.filter(expires_at__gt=timezone.now())
        .exclude(author=user)
        .filter(~Exists(viewed))
        .count()
    )
