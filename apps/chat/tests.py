"""Tests for 1:1 conversations, message privacy, read receipts, and polling."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.chat.models import Conversation, Message
from apps.chat.services import (
    get_or_create_conversation,
    inbox_conversations,
    send_message,
    unread_message_count,
)

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


class ChatBaseTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="alice", email="alice@example.com", password=PASSWORD
        )
        self.bob = User.objects.create_user(
            username="bob", email="bob@example.com", password=PASSWORD
        )
        self.carol = User.objects.create_user(
            username="carol", email="carol@example.com", password=PASSWORD
        )


class ChatModelAndServiceTests(ChatBaseTestCase):
    def test_conversation_pair_is_canonical_and_unique(self):
        first = get_or_create_conversation(self.alice, self.bob)
        second = get_or_create_conversation(self.bob, self.alice)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.user_a_id, min(self.alice.pk, self.bob.pk))
        self.assertEqual(first.user_b_id, max(self.alice.pk, self.bob.pk))
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(first.other_user(self.alice), self.bob)
        self.assertEqual(first.other_user(self.bob), self.alice)
        self.assertIsNone(first.other_user(self.carol))

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(user_a=self.alice, user_b=self.bob)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(user_a=self.bob, user_b=self.bob)
        with self.assertRaises(ValueError):
            get_or_create_conversation(self.alice, self.alice)

    def test_send_message_enforces_participation_and_content(self):
        conversation = get_or_create_conversation(self.alice, self.bob)
        with self.assertRaises(Exception):
            send_message(conversation, self.carol, "Sneaking in")
        with self.assertRaises(ValueError):
            send_message(conversation, self.alice, "   ")
        with self.assertRaises(ValueError):
            send_message(conversation, self.alice, "x" * 2001)

        message = send_message(conversation, self.alice, "  Hello Bob!  ")
        self.assertEqual(message.text, "Hello Bob!")
        self.assertFalse(message.is_read)
        self.assertEqual(conversation.messages.count(), 1)

    def test_inbox_rows_and_unread_counts(self):
        ab = get_or_create_conversation(self.alice, self.bob)
        ac = get_or_create_conversation(self.alice, self.carol)
        send_message(ab, self.bob, "First")
        send_message(ab, self.alice, "Reply")
        send_message(ab, self.bob, "Second")
        send_message(ac, self.carol, "Hi Alice")

        rows = inbox_conversations(self.alice)
        self.assertEqual(len(rows), 2)
        row_by_peer = {row["other_user"].username: row for row in rows}
        self.assertEqual(row_by_peer["bob"]["unread_count"], 2)
        self.assertEqual(row_by_peer["bob"]["last_message"].text, "Second")
        self.assertEqual(row_by_peer["carol"]["unread_count"], 1)
        self.assertEqual(unread_message_count(self.alice), 3)
        self.assertEqual(unread_message_count(self.bob), 1)
        self.assertEqual(unread_message_count(self.carol), 0)


class ChatViewTests(ChatBaseTestCase):
    def test_chat_requires_login(self):
        for url in (reverse("chat:inbox"), reverse("chat:thread", args=[1])):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response["Location"])

    def test_start_conversation_and_view_thread(self):
        self.client.force_login(self.alice)
        inbox = self.client.get(reverse("chat:inbox"))
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, "Start a conversation")

        start_url = reverse("chat:start")
        self.assertEqual(self.client.get(start_url).status_code, 405)
        response = self.client.post(start_url, {"username": "bob"})
        conversation = Conversation.objects.get()
        self.assertRedirects(response, reverse("chat:thread", args=[conversation.pk]))

        thread = self.client.get(reverse("chat:thread", args=[conversation.pk]))
        self.assertEqual(thread.status_code, 200)
        self.assertContains(thread, "@bob")
        self.assertContains(thread, "Say hello to @bob")
        self.assertEqual(thread.context["after"], 0)

        # Starting again reuses the same conversation.
        self.assertRedirects(
            self.client.post(start_url, {"username": "bob"}),
            reverse("chat:thread", args=[conversation.pk]),
        )
        self.assertEqual(Conversation.objects.count(), 1)

        # Self-chat is rejected.
        self.assertRedirects(
            self.client.post(start_url, {"username": "alice"}),
            reverse("chat:inbox"),
        )

    def test_only_participants_can_read_send_or_poll(self):
        conversation = get_or_create_conversation(self.alice, self.bob)
        thread_url = reverse("chat:thread", args=[conversation.pk])
        send_url = reverse("chat:send", args=[conversation.pk])
        poll_url = reverse("chat:poll", args=[conversation.pk])

        self.client.force_login(self.carol)
        self.assertEqual(self.client.get(thread_url).status_code, 403)
        self.assertEqual(self.client.post(send_url, {"text": "Hi"}).status_code, 403)
        self.assertEqual(self.client.get(poll_url).status_code, 403)

    def test_send_and_poll_messages_and_mark_read(self):
        conversation = get_or_create_conversation(self.alice, self.bob)
        send_url = reverse("chat:send", args=[conversation.pk])
        poll_url = reverse("chat:poll", args=[conversation.pk])

        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(send_url).status_code, 405)
        response = self.client.post(
            send_url,
            {"text": "Hi Bob"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 201)
        first_id = response.json()["message"]["id"]
        self.assertEqual(response.json()["message"]["text"], "Hi Bob")
        self.assertTrue(response.json()["message"]["is_mine"])

        self.client.force_login(self.bob)
        poll = self.client.get(poll_url, {"after": 0})
        self.assertEqual(poll.status_code, 200)
        data = poll.json()
        self.assertEqual(len(data["messages"]), 1)
        self.assertEqual(data["messages"][0]["text"], "Hi Bob")
        self.assertFalse(data["messages"][0]["is_mine"])
        self.assertEqual(data["after"], first_id)
        # Polling marks the delivered messages read.
        self.assertIsNotNone(Message.objects.get(pk=first_id).read_at)

        # Viewing the thread also marks messages read.
        self.client.get(reverse("chat:thread", args=[conversation.pk]))
        self.assertIsNotNone(Message.objects.get(pk=first_id).read_at)
        self.assertEqual(self.client.get(poll_url, {"after": first_id}).json()["messages"], [])

        # Bob replies; Alice sees it on poll.
        self.client.post(send_url, {"text": "Hey Alice!"})
        self.client.force_login(self.alice)
        self.assertEqual(unread_message_count(self.alice), 1)
        poll = self.client.get(poll_url, {"after": first_id})
        self.assertEqual(poll.json()["messages"][0]["text"], "Hey Alice!")
        self.assertEqual(unread_message_count(self.alice), 0)

    def test_invalid_send_rejected(self):
        conversation = get_or_create_conversation(self.alice, self.bob)
        send_url = reverse("chat:send", args=[conversation.pk])
        self.client.force_login(self.alice)
        response = self.client.post(
            send_url, {"text": "   "}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Message.objects.count(), 0)

    def test_unread_chat_badge_in_navigation(self):
        conversation = get_or_create_conversation(self.alice, self.bob)
        send_message(conversation, self.bob, "Unread ping")
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Unread messages")


class ChatDrawerTests(ChatBaseTestCase):
    def test_drawer_requires_login(self):
        response = self.client.get(reverse("chat:drawer"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_drawer_lists_recent_conversations_and_unread_counts(self):
        ab = get_or_create_conversation(self.alice, self.bob)
        ac = get_or_create_conversation(self.alice, self.carol)
        send_message(ab, self.bob, "Hello from Bob")
        send_message(ac, self.carol, "Carol only")

        self.client.force_login(self.alice)
        response = self.client.get(
            reverse("chat:drawer"), HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "chat/_drawer.html")
        self.assertContains(response, "@bob")
        self.assertContains(response, "Hello from Bob")
        self.assertContains(response, "@carol")
        self.assertContains(response, reverse("chat:thread", args=[ab.pk]))
        self.assertContains(response, "notification-badge")
        self.assertContains(response, reverse("chat:inbox"))

    def test_drawer_empty_state(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("chat:drawer"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No conversations yet")
        self.assertContains(response, reverse("chat:inbox"))

    def test_drawer_does_not_expose_other_users_conversations(self):
        bc = get_or_create_conversation(self.bob, self.carol)
        send_message(bc, self.bob, "Private Bob-Carol message")

        self.client.force_login(self.alice)
        response = self.client.get(reverse("chat:drawer"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Private Bob-Carol message")
        self.assertNotContains(response, "@bob")
        self.assertContains(response, "No conversations yet")

    def test_home_renders_drawer_launcher_only_for_authenticated_users(self):
        home = reverse("core:home")
        anon = self.client.get(home)
        self.assertNotContains(anon, "data-messages-launcher")
        self.assertNotContains(anon, "data-messages-drawer")

        self.client.force_login(self.alice)
        authed = self.client.get(home)
        self.assertContains(authed, "data-messages-launcher")
        self.assertContains(authed, reverse("chat:drawer"))
        self.assertContains(authed, reverse("chat:inbox") + "#start-chat")
