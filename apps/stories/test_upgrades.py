"""Tests for story likes, comments, mentions, countdown UI, and notifications."""

import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.notifications.models import Notification
from apps.stories.models import (
    Story,
    StoryItem,
    StoryLike,
    StoryMention,
    StoryReply,
)
from apps.stories.services import (
    create_story,
    like_story,
    unlike_story,
)

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_image(name="story.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (80, 120), (90, 70, 180)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class StoryUpgradeBase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_story_upgrade_")
        self.override = override_settings(MEDIA_ROOT=self.temp_media)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.temp_media, True)

        self.alice = User.objects.create_user(
            username="alice", email="alice@example.com", password=PASSWORD
        )
        self.bob = User.objects.create_user(
            username="bob", email="bob@example.com", password=PASSWORD
        )

    def make_story(self, author, caption="", mentions=None, hours_ago=0):
        story = create_story(author, [make_image()], caption=caption, mentions=mentions)
        if hours_ago:
            Story.objects.filter(pk=story.pk).update(
                created_at=timezone.now() - timedelta(hours=hours_ago),
                expires_at=timezone.now() + timedelta(hours=24 - hours_ago),
            )
            story.refresh_from_db()
        return story


class StoryMentionTests(StoryUpgradeBase):
    def test_create_story_with_mention_creates_record_and_notification(self):
        story = self.make_story(
            self.alice,
            caption="Out with @bob",
            mentions="@bob, @alice",
        )
        mentions = list(
            StoryMention.objects.filter(story=story).values_list(
                "user__username", flat=True
            )
        )
        self.assertEqual(mentions, ["bob"])
        notification = Notification.objects.get()
        self.assertEqual(notification.notification_type, Notification.Type.STORY_MENTION)
        self.assertEqual(notification.recipient, self.bob)
        self.assertEqual(notification.actor, self.alice)
        self.assertEqual(notification.story, story)
        self.assertEqual(notification.target_url, story.get_absolute_url())

    def test_unknown_mention_is_rejected_on_create(self):
        with self.assertRaises(ValueError):
            self.make_story(self.alice, mentions="@nobody")

        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("stories:create"),
            {"images": [make_image()], "caption": "Hi", "mentions": "@nobody"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("mentions", response.context["form"].errors)
        self.assertFalse(Story.objects.exists())

    def test_create_form_saves_mentions_and_viewer_displays_them(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("stories:create"),
            {
                "images": [make_image()],
                "caption": "Weekend with @bob",
                "mentions": "@bob",
            },
        )
        story = Story.objects.get()
        self.assertRedirects(response, reverse("stories:view", args=[story.pk]))
        self.assertTrue(
            StoryMention.objects.filter(story=story, user=self.bob).exists()
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.bob,
                notification_type=Notification.Type.STORY_MENTION,
            ).count(),
            1,
        )

        self.client.force_login(self.bob)
        viewer = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertEqual(viewer.status_code, 200)
        self.assertContains(viewer, "story-mentions-list")
        profile_url = reverse("accounts:profile_detail", args=["bob"])
        self.assertContains(
            viewer,
            f'<a class="mention-link" href="{profile_url}">@bob</a>',
        )
        self.assertContains(viewer, "story-mention-chip")
        self.assertTrue(self.bob.story_views.filter(story=story).exists())


class StoryViewerActionsTests(StoryUpgradeBase):
    def test_viewer_shows_like_comment_share_actions_and_live_countdown(self):
        story = self.make_story(self.alice, caption="Sunset")
        self.client.force_login(self.bob)
        response = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-story-like")
        self.assertContains(response, "data-story-like-count>0</span>")
        self.assertContains(response, "data-story-comment-toggle")
        self.assertContains(response, "data-story-comment-count>0</span>")
        self.assertContains(response, "data-share-url")
        self.assertContains(response, "Ends in")
        self.assertContains(response, 'data-expires-at="')
        self.assertContains(response, f'data-url="{reverse("stories:like", args=[story.pk])}"')
        self.assertContains(response, 'data-action="like"')

        self.client.force_login(self.alice)
        owner_view = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertNotContains(owner_view, "data-story-like")
        self.assertContains(owner_view, "data-story-comment-count")
        self.assertContains(owner_view, "Comments")

    def test_story_like_service_and_json_endpoint(self):
        story = self.make_story(self.alice)
        with self.assertRaises(ValueError):
            like_story(story, self.alice)
        like, created = like_story(story, self.bob)
        self.assertTrue(created)
        self.assertEqual(like.user, self.bob)
        duplicate, created_again = like_story(story, self.bob)
        self.assertFalse(created_again)
        self.assertEqual(duplicate.pk, like.pk)
        self.assertEqual(StoryLike.objects.filter(story=story).count(), 1)
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.Type.STORY_LIKE
            ).count(),
            1,
        )
        self.assertEqual(unlike_story(story, self.bob), 1)
        self.assertFalse(StoryLike.objects.filter(story=story).exists())
        self.assertEqual(Notification.objects.count(), 1)

        expired = self.make_story(self.alice, hours_ago=25)
        with self.assertRaises(ValueError):
            like_story(expired, self.bob)

        self.client.force_login(self.bob)
        url = reverse("stories:like", args=[story.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        liked = self.client.post(
            url, {"action": "like"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(liked.status_code, 200)
        self.assertEqual(
            liked.json(),
            {
                "ok": True,
                "story_id": story.pk,
                "liked": True,
                "like_count": 1,
                "action": "unlike",
            },
        )
        repeat = self.client.post(
            url, {"action": "like"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(repeat.json()["like_count"], 1)
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.Type.STORY_LIKE
            ).count(),
            1,
        )
        unliked = self.client.post(
            url, {"action": "unlike"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertFalse(unliked.json()["liked"])
        self.assertEqual(unliked.json()["like_count"], 0)
        self.assertEqual(unliked.json()["action"], "like")

        self.client.force_login(self.alice)
        own_like = self.client.post(
            url, {"action": "like"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(own_like.status_code, 400)
        self.assertIn("cannot like your own story", own_like.json()["detail"])

        self.client.logout()
        anonymous = self.client.post(url, {"action": "like"})
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn(reverse("accounts:login"), anonymous["Location"])

    def test_story_like_json_updates_like_count_in_viewer(self):
        story = self.make_story(self.alice)
        self.client.force_login(self.bob)
        self.client.post(
            reverse("stories:like", args=[story.pk]),
            {"action": "like"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        viewer = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertContains(viewer, "data-story-like-count>1</span>")
        self.assertContains(viewer, 'data-action="unlike"')
        self.assertContains(viewer, "is-active")

    def test_ajax_reply_returns_updated_comment_count(self):
        story = self.make_story(self.alice)
        self.client.force_login(self.bob)
        url = reverse("stories:reply", args=[story.pk])
        response = self.client.post(
            url, {"text": "Love this"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["comment_count"], 1)
        self.assertEqual(payload["reply"], {"text": "Love this", "actor": "bob"})
        self.assertEqual(StoryReply.objects.filter(story=story).count(), 1)

        viewer = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertContains(viewer, "data-story-comment-count>1</span>")

        invalid = self.client.post(
            url, {"text": ""}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("detail", invalid.json())


class StoryNotificationTests(StoryUpgradeBase):
    def test_story_mention_notification_renders_with_story_link_and_thumb(self):
        story = self.make_story(self.alice, mentions="@bob")
        self.client.force_login(self.bob)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "mentioned you in a story")
        self.assertContains(response, "View story")
        self.assertContains(response, story.get_absolute_url())
        first_item = story.items.first()
        self.assertContains(response, first_item.image.url)
        self.assertContains(response, "notification-thumb")

    def test_story_like_notification_renders_for_owner(self):
        story = self.make_story(self.bob)
        like_story(story, self.alice)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "liked your story")
        self.assertContains(response, "View story")
        self.assertContains(response, story.get_absolute_url())

    def test_story_notification_survives_story_deletion(self):
        story = self.make_story(self.alice, mentions="@bob")
        notification = Notification.objects.get()
        story.delete()
        notification.refresh_from_db()
        self.assertIsNone(notification.story)
        self.assertEqual(notification.target_url, self.alice.get_absolute_url())
        self.assertEqual(Notification.objects.count(), 1)

    def test_story_like_notification_deduplicated(self):
        story = self.make_story(self.bob)
        like_story(story, self.alice)
        unlike_story(story, self.alice)
        like_story(story, self.alice)
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.bob,
                actor=self.alice,
                notification_type=Notification.Type.STORY_LIKE,
                story=story,
            ).count(),
            1,
        )
