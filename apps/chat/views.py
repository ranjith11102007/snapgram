"""Chat inbox, conversations, sending messages, and HTTP polling."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.chat.forms import MessageForm, StartChatForm
from apps.chat.models import Conversation, Message
from apps.chat.services import (
    chat_contacts,
    get_or_create_conversation,
    inbox_conversations,
    mark_messages_read,
    message_payload,
    require_participant,
    send_message,
)

User = get_user_model()
THREAD_LIMIT = 50


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or request.content_type == "application/json"
    )


@login_required
@require_GET
def chat_drawer(request):
    """Lazy HTML fragment of recent conversations for the floating Messages drawer."""
    return render(
        request,
        "chat/_drawer.html",
        {"conversations": inbox_conversations(request.user)},
    )


@login_required
def chat_inbox(request):
    """List the user's conversations and people they can message."""
    return render(
        request,
        "chat/inbox.html",
        {
            "conversations": inbox_conversations(request.user),
            "contacts": chat_contacts(request.user),
            "start_form": StartChatForm(),
        },
    )


@login_required
@require_POST
def chat_start(request):
    """Start (or reuse) a 1:1 conversation with a username."""
    form = StartChatForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a valid username.")
        return redirect("chat:inbox")

    other = get_object_or_404(User, username=form.cleaned_data["username"])
    try:
        conversation = get_or_create_conversation(request.user, other)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("chat:inbox")
    return redirect("chat:thread", pk=conversation.pk)


@login_required
def chat_thread(request, pk):
    """Render the conversation history and poll endpoint."""
    conversation = get_object_or_404(Conversation, pk=pk)
    require_participant(conversation, request.user)
    mark_messages_read(conversation, request.user)
    history = list(
        Message.objects.filter(conversation=conversation)
        .select_related("sender__profile")
        .order_by("-pk")[:THREAD_LIMIT]
    )
    history.reverse()
    return render(
        request,
        "chat/thread.html",
        {
            "conversation": conversation,
            "other_user": conversation.other_user(request.user),
            "messages": history,
            "after": history[-1].pk if history else 0,
            "form": MessageForm(),
        },
    )


@login_required
@require_POST
def chat_send(request, pk):
    """POST: send a text message to an existing conversation."""
    conversation = get_object_or_404(Conversation, pk=pk)
    require_participant(conversation, request.user)
    form = MessageForm(request.POST)
    if form.is_valid():
        try:
            message = send_message(
                conversation, request.user, form.cleaned_data["text"]
            )
        except ValueError as exc:
            form.add_error("text", exc)
        else:
            if _wants_json(request):
                return JsonResponse(
                    {"message": message_payload(message, request.user)}, status=201
                )
            return redirect("chat:thread", pk=conversation.pk)

    if _wants_json(request):
        return JsonResponse({"detail": "Invalid message."}, status=400)
    messages.error(request, "Write a message before sending.")
    return redirect("chat:thread", pk=conversation.pk)


@login_required
@require_GET
def chat_poll(request, pk):
    """GET JSON: return messages newer than `after`, marking them read."""
    conversation = get_object_or_404(Conversation, pk=pk)
    require_participant(conversation, request.user)
    try:
        after = max(0, int(request.GET.get("after", 0)))
    except (TypeError, ValueError):
        after = 0

    new_messages = list(
        Message.objects.filter(conversation=conversation, pk__gt=after)
        .select_related("sender__profile")
        .order_by("pk")[:THREAD_LIMIT]
    )
    mark_messages_read(conversation, request.user)
    payload = [message_payload(message, request.user) for message in new_messages]
    return JsonResponse(
        {
            "messages": payload,
            "after": payload[-1]["id"] if payload else after,
        }
    )
