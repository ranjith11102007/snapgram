"""Tests for 24-hour stories, viewers, reactions, replies, and privacy."""

import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.stories.models import Story, StoryItem, StoryReaction, StoryReply, StoryView
from apps.stories.services import (
    active_story_queryset,
    create_story,
    prune_expired_stories,
    react_to_story,
    reply_to_story,
    story_authors_for,
)

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_image(name="story.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (80, 120), (90, 70, 180)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class StoryBaseTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_story_media_")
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

    def make_story(self, author, caption="", hours_ago=0):
        story = create_story(author, [make_image()], caption=caption)
        if hours_ago:
            Story.objects.filter(pk=story.pk).update(
                created_at=timezone.now() - timedelta(hours=hours_ago),
                expires_at=timezone.now() + timedelta(hours=24 - hours_ago),
            )
            story.refresh_from_db()
        return story


class StoryModelAndServiceTests(StoryBaseTestCase):
    def test_story_lives_for_24_hours_and_enforces_expiry_after_creation(self):
        story = self.make_story(self.alice)
        self.assertTrue(story.is_active)
        self.assertAlmostEqual(
            (story.expires_at - story.created_at).total_seconds(), 24 * 3600, delta=5
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Story.objects.create(
                    author=self.alice,
                    expires_at=story.created_at - timedelta(minutes=1),
                )

    def test_expired_stories_excluded_and_pruned_with_files(self):
        story = self.make_story(self.alice, hours_ago=25)
        self.assertFalse(story.is_active)
        image_name = story.items.first().image.name
        self.assertEqual(story_authors_for(self.bob), [])
        self.assertEqual(prune_expired_stories(), 1)
        self.assertEqual(Story.objects.count(), 0)
        self.assertEqual(StoryItem.objects.count(), 0)
        self.assertFalse(story.items.count())

    def test_create_story_rejects_invalid_and_too_many_images(self):
        bad = SimpleUploadedFile("bad.png", b"not-an-image", content_type="image/png")
        with self.assertRaises(ValueError):
            create_story(self.alice, [bad])
        with self.assertRaises(ValueError):
            create_story(self.alice, [make_image()] * 4)
        self.assertEqual(Story.objects.count(), 0)

    def test_create_story_reencodes_to_webp(self):
        story = self.make_story(self.alice)
        self.assertEqual(story.items.count(), 1)
        self.assertTrue(story.items.first().image.name.endswith(".webp"))

    def test_story_authors_group_and_track_seen_state(self):
        alice_story = self.make_story(self.alice)
        bob_story = self.make_story(self.bob)
        StoryView.objects.create(story=bob_story, viewer=self.alice)
        entries = {entry["user"].pk: entry for entry in story_authors_for(self.alice)}
        self.assertTrue(entries[self.alice.pk]["unseen"])
        self.assertFalse(entries[self.bob.pk]["unseen"])
        self.assertEqual(entries[self.alice.pk]["story"].pk, alice_story.pk)

    def test_view_reaction_and_reply_services_enforce_rules(self):
        story = self.make_story(self.alice)
        with self.assertRaises(ValueError):
            react_to_story(story, self.alice, "🔥")
        with self.assertRaises(ValueError):
            react_to_story(story, self.bob, "💩")
        reaction = react_to_story(story, self.bob, "🔥")
        self.assertEqual(StoryReaction.objects.filter(story=story).count(), 1)
        self.assertEqual(reaction.emoji, "🔥")
        react_to_story(story, self.bob, "❤️")
        self.assertEqual(StoryReaction.objects.get(story=story, actor=self.bob).emoji, "❤️")

        with self.assertRaises(ValueError):
            reply_to_story(story, self.alice, "my own reply")
        with self.assertRaises(ValueError):
            reply_to_story(story, self.bob, "   ")
        reply = reply_to_story(story, self.bob, "Nice shot!")
        self.assertEqual(reply.text, "Nice shot!")

        expired = self.make_story(self.alice, hours_ago=25)
        with self.assertRaises(ValueError):
            react_to_story(expired, self.bob, "🔥")
        with self.assertRaises(ValueError):
            reply_to_story(expired, self.bob, "Too late")


class StoryViewTests(StoryBaseTestCase):
    def test_story_routes_require_login(self):
        for url in (
            reverse("stories:list"),
            reverse("stories:create"),
            reverse("stories:replies"),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response["Location"])

    def test_create_and_view_story(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("stories:create"),
            {
                "images": [make_image("a.png"), make_image("b.png")],
                "caption": "Weekend light",
            },
        )
        story = Story.objects.get()
        self.assertRedirects(response, reverse("stories:view", args=[story.pk]))
        self.assertEqual(story.items.count(), 2)
        self.assertEqual(story.items.first().caption, "Weekend light")

        viewer = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertEqual(viewer.status_code, 200)
        self.assertContains(viewer, "Weekend light")
        self.assertContains(viewer, "Your story insights")
        self.assertContains(viewer, "Delete story")

        self.client.force_login(self.bob)
        response = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reply to @alice")
        self.assertNotContains(response, "Your story insights")
        self.assertEqual(StoryView.objects.filter(story=story, viewer=self.bob).count(), 1)

    def test_reactions_and_replies_via_post(self):
        story = self.make_story(self.alice)
        self.client.force_login(self.bob)
        react_url = reverse("stories:react", args=[story.pk])
        self.assertEqual(self.client.get(react_url).status_code, 405)
        response = self.client.post(
            react_url, {"emoji": "🔥"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["emoji"], "🔥")

        bad = self.client.post(
            react_url, {"emoji": "💩"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(bad.status_code, 400)

        reply_url = reverse("stories:reply", args=[story.pk])
        self.assertEqual(self.client.get(reply_url).status_code, 405)
        self.assertRedirects(
            self.client.post(reply_url, {"text": "Great shot!"}),
            reverse("stories:view", args=[story.pk]),
        )
        self.assertEqual(StoryReply.objects.get(story=story).text, "Great shot!")

        self.client.force_login(self.alice)
        inbox = self.client.get(reverse("stories:replies"))
        self.assertContains(inbox, "Great shot!")
        self.assertContains(inbox, "@bob")

        self.client.force_login(self.bob)
        self.assertNotContains(
            self.client.get(reverse("stories:replies")), "Great shot!"
        )

    def test_only_owner_can_delete_story(self):
        story = self.make_story(self.alice)
        delete_url = reverse("stories:delete", args=[story.pk])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.assertTrue(Story.objects.filter(pk=story.pk).exists())

        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(delete_url).status_code, 405)
        self.assertRedirects(self.client.post(delete_url), reverse("stories:list"))
        self.assertFalse(Story.objects.filter(pk=story.pk).exists())

    def test_expired_story_returns_404(self):
        expired = self.make_story(self.alice, hours_ago=25)
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.get(reverse("stories:view", args=[expired.pk])).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                reverse("stories:react", args=[expired.pk]), {"emoji": "🔥"}
            ).status_code,
            404,
        )

    def test_home_feed_strip_shows_only_real_active_stories(self):
        story = self.make_story(self.alice)
        self.make_story(self.bob, hours_ago=25)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'class="stories-strip"')
        self.assertContains(response, reverse("stories:view", args=[story.pk]))
        self.assertEqual(len(response.context["story_authors"]), 1)


def make_video(name="clip.mp4", content_type="video/mp4", content=None):
    """Return a tiny upload carrying a recognizable MP4 or WebM signature."""
    if content is None:
        if name.lower().endswith(".webm"):
            content = b"\x1aE\xdf\xa3\x9fB\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04"
        else:
            content = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    return SimpleUploadedFile(name, content, content_type=content_type)


class StoryVideoTests(StoryBaseTestCase):
    def test_create_mixed_photo_video_story_with_trims_and_viewer_controls(self):
        import json
        import os

        edits = [
            {"trim_start_ms": 0, "trim_end_ms": 0},
            {"trim_start_ms": 1000, "trim_end_ms": 6000},
        ]
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("stories:create"),
            {
                "images": [make_image("cover.png"), make_video("clip.mp4")],
                "caption": "Mixed story",
                "edits": json.dumps(edits),
            },
        )
        story = Story.objects.get()
        self.assertRedirects(response, reverse("stories:view", args=[story.pk]))
        items = list(story.items.all())
        self.assertEqual(len(items), 2)
        self.assertFalse(items[0].is_video)
        self.assertTrue(items[1].is_video)
        self.assertEqual(items[1].trim_start_ms, 1000)
        self.assertEqual(items[1].trim_end_ms, 6000)
        self.assertEqual(items[1].video_type, "video/mp4")
        self.assertTrue(items[1].video.name.endswith(".mp4"))
        self.assertTrue(os.path.exists(items[1].video.path))

        viewer = self.client.get(reverse("stories:view", args=[story.pk]))
        self.assertEqual(viewer.status_code, 200)
        self.assertContains(viewer, "data-story-video")
        self.assertContains(viewer, 'data-trim-start="1000"')
        self.assertContains(viewer, 'data-trim-end="6000"')
        self.assertContains(viewer, 'type="video/mp4"')
        self.assertContains(viewer, "data-story-video-toggle")
        self.assertContains(viewer, "data-story-video-back")
        self.assertContains(viewer, "data-story-video-forward")
        self.assertContains(viewer, "data-story-video-fullscreen")
        self.assertContains(viewer, "data-story-video-mute")

    def test_create_accepts_webm_video(self):
        story = create_story(
            self.alice,
            [make_video("clip.webm", "video/webm")],
            caption="WebM",
        )
        item = story.items.get()
        self.assertTrue(item.is_video)
        self.assertEqual(item.video_type, "video/webm")
        self.assertEqual(active_story_queryset().get(pk=story.pk).video_count, 1)

    def test_create_form_documents_shared_50_mb_video_limit(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("stories:create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "videos up to 50 MB")

    def test_create_rejects_invalid_video_signatures_and_extensions(self):
        bad_mp4 = make_video("bad.mp4", "video/mp4", content=b"not-a-real-video")
        with self.assertRaises(ValueError):
            create_story(self.alice, [bad_mp4])

        fake_ext = make_video("clip.avi", "video/mp4")
        with self.assertRaises(ValueError):
            create_story(self.alice, [fake_ext])

        mismatch = make_video("clip.webm", "video/mp4")
        with self.assertRaises(ValueError):
            create_story(self.alice, [mismatch])

        self.assertEqual(Story.objects.count(), 0)

    def test_create_rejects_invalid_video_edits_via_form(self):
        import json

        self.client.force_login(self.alice)
        too_short = self.client.post(
            reverse("stories:create"),
            {
                "images": [make_video("clip.mp4")],
                "caption": "",
                "edits": json.dumps([{"trim_start_ms": 2000, "trim_end_ms": 2500}]),
            },
        )
        self.assertEqual(too_short.status_code, 200)
        self.assertContains(too_short, "at least 1 second")
        self.assertEqual(Story.objects.count(), 0)

        too_long = self.client.post(
            reverse("stories:create"),
            {
                "images": [make_video("clip.mp4")],
                "caption": "",
                "edits": json.dumps([{"trim_start_ms": 0, "trim_end_ms": 61000}]),
            },
        )
        self.assertEqual(too_long.status_code, 200)
        self.assertContains(too_long, "at most 60 seconds")
        self.assertEqual(Story.objects.count(), 0)

        bad_sig = self.client.post(
            reverse("stories:create"),
            {
                "images": [
                    make_video("bad.mp4", "video/mp4", content=b"definitely-not-mp4")
                ],
                "caption": "",
            },
        )
        self.assertEqual(bad_sig.status_code, 200)
        self.assertContains(bad_sig, "valid MP4 or WebM")
        self.assertEqual(Story.objects.count(), 0)

    def test_deleting_and_pruning_video_stories_removes_files(self):
        import os

        story = create_story(
            self.alice,
            [make_image("cover.png"), make_video("clip.mp4")],
        )
        items = list(story.items.all())
        paths = [item.image.path if item.image else item.video.path for item in items]
        for path in paths:
            self.assertTrue(os.path.exists(path))

        self.client.force_login(self.alice)
        self.assertRedirects(
            self.client.post(reverse("stories:delete", args=[story.pk])),
            reverse("stories:list"),
        )
        for path in paths:
            self.assertFalse(os.path.exists(path))

        expired = create_story(self.alice, [make_video("gone.mp4")])
        expired_item = expired.items.get()
        expired_path = expired_item.video.path
        Story.objects.filter(pk=expired.pk).update(
            created_at=timezone.now() - timedelta(hours=25),
            expires_at=timezone.now() - timedelta(hours=1),
        )
        self.assertEqual(prune_expired_stories(), 1)
        self.assertFalse(os.path.exists(expired_path))
