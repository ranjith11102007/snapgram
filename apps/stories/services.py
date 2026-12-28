"""Story creation, active-story queries, views, reactions, replies, and pruning."""

import re

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from apps.notifications.services import notify_story_like, notify_story_mention

from apps.core.image_utils import (
    ImageValidationError,
    delete_image_file,
    process_image,
)
from apps.core.video_utils import (
    MAX_STORY_CLIP_MS,
    delete_video_file,
    is_video_upload,
    validate_video_upload,
)
from apps.stories.models import (
    STORY_LIFETIME,
    Story,
    StoryItem,
    StoryLike,
    StoryMention,
    StoryReaction,
    StoryReply,
    StoryView,
)

MAX_STORY_IMAGES = 3
MAX_STORY_SIDE = 1080
MIN_STORY_CLIP_MS = 1000
MAX_STORY_MENTIONS = 10
MENTION_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.+-]+$")


def resolve_mention_users(raw_mentions, author):
    """Resolve @usernames typed for a story into existing active users.

    Accepts a raw string separated by spaces/commas or a list of usernames.
    Unknown usernames raise ValueError so the create form can show an error.
    The author is silently ignored if they mention themselves.
    """
    if not raw_mentions:
        return []
    if isinstance(raw_mentions, str):
        tokens = re.split(r"[\s,]+", raw_mentions)
    else:
        tokens = [str(token) for token in raw_mentions]
    usernames = []
    seen = set()
    for token in tokens:
        cleaned = token.strip().lstrip("@").strip()
        if not cleaned:
            continue
        if not MENTION_USERNAME_RE.match(cleaned):
            raise ValueError(f"@{cleaned} is not a valid SNAPGRAM username.")
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        usernames.append(cleaned)
    if len(usernames) > MAX_STORY_MENTIONS:
        raise ValueError(
            f"Mention at most {MAX_STORY_MENTIONS} people in one story."
        )
    if not usernames:
        return []
    User = get_user_model()
    username_query = Q()
    for name in usernames:
        username_query |= Q(username__iexact=name)
    found = {
        user.username.lower(): user
        for user in User.objects.filter(
            username_query, is_active=True
        ).only("id", "username")
    }
    unknown = [name for name in usernames if name.lower() not in found]
    if unknown:
        labels = ", ".join("@" + name for name in unknown)
        raise ValueError(f"No SNAPGRAM account found for {labels}.")
    resolved = []
    seen_ids = set()
    for name in usernames:
        user = found[name.lower()]
        if user.pk == author.pk or user.pk in seen_ids:
            continue
        seen_ids.add(user.pk)
        resolved.append(user)
    return resolved


def active_story_queryset():
    """Stories that have not yet expired, with items and author profiles loaded."""
    return (
        Story.objects.filter(expires_at__gt=timezone.now())
        .select_related("author__profile")
        .prefetch_related("items")
        .annotate(
            items_count=Count("items", distinct=True),
            video_count=Count(
                "items", filter=Q(items__video__gt=""), distinct=True
            ),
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


def _coerce_milliseconds(value):
    """Convert an optional client trim value into non-negative integer ms."""
    if value in (None, ""):
        return 0
    if isinstance(value, bool):
        raise ValueError("Could not read the story edits.")
    try:
        milliseconds = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Could not read the story edits.") from exc
    if milliseconds < 0:
        raise ValueError("Video trim points cannot be negative.")
    return milliseconds


def normalize_story_edits(raw_edits, item_count):
    """Validate client editor metadata and align it with the uploaded files.

    Each entry may contain trim_start_ms/trim_end_ms (or start_ms/end_ms).
    Images ignore trim values; videos may use 0/0 to mean the full clip.
    """
    if not raw_edits:
        return [
            {"trim_start_ms": 0, "trim_end_ms": 0} for _ in range(item_count)
        ]
    if not isinstance(raw_edits, (list, tuple)) or len(raw_edits) != item_count:
        raise ValueError(
            "The story edits did not match the selected files. Reload and try again."
        )

    normalized = []
    for entry in raw_edits:
        if not isinstance(entry, dict):
            raise ValueError("Could not read the story edits.")
        start = _coerce_milliseconds(
            entry.get("trim_start_ms", entry.get("start_ms", 0))
        )
        end = _coerce_milliseconds(
            entry.get("trim_end_ms", entry.get("end_ms", 0))
        )
        if end:
            if end <= start:
                raise ValueError("The video trim end must be after its start.")
            if end - start < MIN_STORY_CLIP_MS:
                raise ValueError(
                    "Each trimmed video clip must be at least 1 second long."
                )
            if end > MAX_STORY_CLIP_MS:
                raise ValueError("Video clips can be at most 60 seconds long.")
        elif start > MAX_STORY_CLIP_MS:
            raise ValueError("Video clips can be at most 60 seconds long.")
        normalized.append({"trim_start_ms": start, "trim_end_ms": end})
    return normalized


def create_story(author, uploads, caption="", edits=None, mentions=None):
    """Validate and store a new 24-hour photo/video story; returns the Story.

    Raises ImageValidationError or VideoValidationError (both ValueError) on
    invalid input, or plain ValueError for invalid edits, item counts, or
    mentioned usernames.
    """
    uploads = [upload for upload in uploads if upload]
    if not uploads:
        raise ImageValidationError(
            "Choose at least one photo or video for your story."
        )
    if len(uploads) > MAX_STORY_IMAGES:
        raise ValueError(
            f"A story can contain at most {MAX_STORY_IMAGES} photos or videos."
        )
    mentioned_users = resolve_mention_users(mentions, author)

    normalized_edits = normalize_story_edits(edits, len(uploads))
    prepared = []
    for upload, edit in zip(uploads, normalized_edits):
        if is_video_upload(upload):
            suffix = validate_video_upload(upload)
            prepared.append(
                {
                    "kind": "video",
                    "upload": upload,
                    "suffix": suffix,
                    "trim_start_ms": edit["trim_start_ms"],
                    "trim_end_ms": edit["trim_end_ms"],
                }
            )
        else:
            content = process_image(upload, max_side=MAX_STORY_SIDE, quality=85)
            prepared.append({"kind": "image", "content": content})

    with transaction.atomic():
        now = timezone.now()
        story = Story.objects.create(
            author=author, expires_at=now + STORY_LIFETIME
        )
        for index, entry in enumerate(prepared):
            item = StoryItem(
                story=story,
                caption=caption.strip(),
                position=index,
            )
            if entry["kind"] == "image":
                item.image.save(f"story-{index}.webp", entry["content"], save=False)
            else:
                item.trim_start_ms = entry["trim_start_ms"]
                item.trim_end_ms = entry["trim_end_ms"]
                item.video.save(
                    f"story-{index}{entry['suffix']}", entry["upload"], save=False
                )
            item.save()
        for mentioned in mentioned_users:
            StoryMention.objects.get_or_create(story=story, user=mentioned)
            notify_story_mention(author, story, mentioned)
    return story


def _delete_story_item_files(items):
    """Delete both photo and video files belonging to story items."""
    for item in items:
        if item.image:
            delete_image_file(item.image)
        if item.video:
            delete_video_file(item.video)


def delete_story(story):
    """Delete a story and its photo/video files from storage."""
    items = list(story.items.all())
    story.delete()
    _delete_story_item_files(items)


def record_view(story, viewer):
    """Mark a story as viewed by *viewer* (no-op for the story owner)."""
    if story.author_id == viewer.pk or not story.is_active:
        return False
    _, created = StoryView.objects.get_or_create(story=story, viewer=viewer)
    return created


def like_story(story, user):
    """Like an active story; returns (StoryLike, created).

    Story owners cannot like their own story.
    """
    if not story.is_active:
        raise ValueError("This story has expired.")
    if story.author_id == user.pk:
        raise ValueError("You cannot like your own story.")
    like, created = StoryLike.objects.get_or_create(story=story, user=user)
    if created:
        notify_story_like(user, story)
    return like, created


def unlike_story(story, user):
    """Remove a like from a story; returns the number of deleted rows."""
    deleted, _ = StoryLike.objects.filter(story=story, user=user).delete()
    return deleted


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
    """Remove expired stories and their stored media; returns the deleted count."""
    expired = list(
        Story.objects.filter(expires_at__lte=timezone.now()).prefetch_related("items")
    )
    if not expired:
        return 0
    items = [item for story in expired for item in story.items.all()]
    Story.objects.filter(pk__in=[story.pk for story in expired]).delete()
    _delete_story_item_files(items)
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
