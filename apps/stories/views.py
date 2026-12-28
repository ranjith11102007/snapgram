"""Story list, creation, full-screen viewer, reactions, replies, and deletion."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.image_utils import ImageValidationError
from apps.core.video_utils import VideoValidationError
from apps.stories.forms import StoryCreateForm, StoryReplyForm
from apps.stories.models import Story, StoryLike, StoryReaction, StoryReply
from apps.stories.services import (
    create_story,
    delete_story,
    like_story,
    prune_expired_stories,
    react_to_story,
    record_view,
    reply_to_story,
    story_authors_for,
    unlike_story,
)


def _remaining_label(expires_at, now=None):
    """Human-friendly countdown used for the live story expiry timer."""
    now = now or timezone.now()
    seconds = int((expires_at - now).total_seconds())
    if seconds <= 0:
        return "Ended"
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    if hours:
        return f"Ends in {hours}h {minutes}m"
    if minutes:
        return f"Ends in {minutes}m"
    return "Ends in under 1m"


def _active_story(pk):
    """Only active (unexpired) stories are accessible."""
    return get_object_or_404(
        Story.objects.select_related("author__profile").prefetch_related("items"),
        pk=pk,
        expires_at__gt=timezone.now(),
    )


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or request.content_type == "application/json"
    )


@login_required
def story_list(request):
    """Active stories grouped by author, with own stories and received replies."""
    pruned = prune_expired_stories()
    if pruned:
        messages.info(request, f"Removed {pruned} expired story{pruned|pluralize}.")

    authors = story_authors_for(request.user)
    own_stories = [
        entry for entry in authors if entry["user"].pk == request.user.pk
    ][:10]
    received_replies = (
        StoryReply.objects.filter(
            story__author=request.user, story__expires_at__gt=timezone.now()
        )
        .select_related("actor__profile", "story")
        .order_by("-created_at")[:25]
    )
    return render(
        request,
        "stories/list.html",
        {
            "story_authors": authors,
            "own_stories": own_stories,
            "received_replies": received_replies,
        },
    )


@login_required
def story_create(request):
    """Upload 1-3 photos and/or videos to a new 24-hour story."""
    if request.method == "POST":
        form = StoryCreateForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            try:
                story = create_story(
                    request.user,
                    form.cleaned_data["images"],
                    caption=form.cleaned_data["caption"],
                    edits=form.cleaned_data.get("edits") or None,
                    mentions=form.cleaned_data.get("mentions") or None,
                )
            except (ImageValidationError, VideoValidationError, ValueError) as exc:
                form.add_error("images", str(exc))
            else:
                messages.success(request, "Your story is live for 24 hours.")
                return redirect("stories:view", pk=story.pk)
    else:
        form = StoryCreateForm(user=request.user)

    return render(request, "stories/create.html", {"form": form})


@login_required
def story_view(request, pk):
    """Snapchat-inspired full-screen story viewer."""
    story = _active_story(pk)
    record_view(story, request.user)

    reactions = list(story.reactions.select_related("actor__profile")[:50])
    my_reaction = next(
        (r.emoji for r in reactions if r.actor_id == request.user.pk), None
    )
    is_owner = story.author_id == request.user.pk
    context = {
        "story": story,
        "items": list(story.items.all()),
        "is_owner": is_owner,
        "viewers": (
            list(story.views.select_related("viewer__profile").order_by("-viewed_at")[:25])
            if is_owner
            else []
        ),
        "reactions": reactions if is_owner else [],
        "my_reaction": my_reaction,
        "reply_form": StoryReplyForm(),
        "allowed_emojis": StoryReaction.ALLOWED_EMOJIS,
        "like_count": story.likes.count(),
        "user_liked": (
            False
            if is_owner
            else StoryLike.objects.filter(story=story, user=request.user).exists()
        ),
        "comment_count": story.replies.count(),
        "mentions": list(story.mentions.select_related("user__profile")),
        "remaining_label": _remaining_label(story.expires_at),
    }
    if request.GET.get("format") == "json":
        return JsonResponse(
            {
                "story_id": story.pk,
                "viewed": True,
                "view_count": story.views.count(),
                "reaction_count": len(reactions),
            }
        )
    return render(request, "stories/viewer.html", context)


@login_required
@require_POST
def story_react(request, pk):
    """POST: add or replace an emoji reaction on an active story."""
    story = _active_story(pk)
    emoji = request.POST.get("emoji", "")
    try:
        react_to_story(story, request.user, emoji)
    except ValueError as exc:
        if _wants_json(request):
            return JsonResponse({"detail": str(exc)}, status=400)
        messages.error(request, str(exc))
        return redirect("stories:view", pk=pk)

    if _wants_json(request):
        return JsonResponse(
            {"ok": True, "emoji": emoji, "reaction_count": story.reactions.count()}
        )
    messages.success(request, "Reaction sent.")
    return redirect("stories:view", pk=pk)


@login_required
@require_POST
def story_like(request, pk):
    """POST: like or unlike an active story (JSON for AJAX, redirect otherwise)."""
    story = _active_story(pk)
    action = request.POST.get("action")
    liked_before = StoryLike.objects.filter(story=story, user=request.user).exists()
    try:
        if action == "like" or (action not in {"unlike", "like"} and not liked_before):
            like_story(story, request.user)
            liked = True
        else:
            unlike_story(story, request.user)
            liked = False
    except ValueError as exc:
        if _wants_json(request):
            return JsonResponse({"detail": str(exc)}, status=400)
        messages.error(request, str(exc))
        return redirect("stories:view", pk=pk)

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "story_id": story.pk,
                "liked": liked,
                "like_count": story.likes.count(),
                "action": "unlike" if liked else "like",
            }
        )
    return redirect("stories:view", pk=pk)


@login_required
@require_POST
def story_reply(request, pk):
    """POST: send a private reply to an active story."""
    story = _active_story(pk)
    form = StoryReplyForm(request.POST)
    if form.is_valid():
        try:
            reply = reply_to_story(story, request.user, form.cleaned_data["text"])
        except ValueError as exc:
            form.add_error("text", str(exc))
        else:
            if _wants_json(request):
                return JsonResponse(
                    {
                        "ok": True,
                        "comment_count": story.replies.count(),
                        "reply": {"text": reply.text, "actor": request.user.username},
                    }
                )
            messages.success(request, "Reply sent to @" + story.author.username + ".")
            return redirect("stories:view", pk=pk)
    if _wants_json(request):
        errors = form.errors.get("text") or form.errors.get("__all__")
        detail = errors[0] if errors else "Please enter a valid reply."
        return JsonResponse({"detail": detail}, status=400)
    messages.error(request, "Please enter a valid reply.")
    return redirect("stories:view", pk=pk)


@login_required
@require_POST
def story_delete(request, pk):
    """POST: only the story owner may delete their story."""
    story = get_object_or_404(Story, pk=pk)
    if story.author_id != request.user.pk:
        raise PermissionDenied("You can only delete your own stories.")
    delete_story(story)
    messages.success(request, "Your story was deleted.")
    return redirect("stories:list")


@login_required
def story_replies(request):
    """Owner-only inbox of replies to active stories."""
    replies = (
        StoryReply.objects.filter(
            story__author=request.user, story__expires_at__gt=timezone.now()
        )
        .select_related("actor__profile", "story")
        .order_by("-created_at")[:50]
    )
    return render(request, "stories/replies.html", {"replies": replies})
