"""Tests for reel uploads, feed, navigation, and shared post features."""

import io
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from apps.chat.models import Conversation, Message
from apps.chat.services import (
    get_or_create_conversation,
    message_payload,
    send_post_message,
)
from apps.core.models import ContentReport
from apps.notifications.models import Notification
from apps.social.models import Follow
from apps.posts.models import Comment, Post, PostLike, SavedPost, post_video_upload_path
from apps.posts.services import like_post

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_mp4_bytes():
    return b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def make_webm_bytes():
    return b"\x1aE\xdf\xa3" + b"\x00" * 64


def make_video_upload(name="reel.mp4", content_type="video/mp4", content=None):
    if content is None:
        content = make_webm_bytes() if name.lower().endswith(".webm") else make_mp4_bytes()
    return SimpleUploadedFile(name, content, content_type=content_type)


def make_photo_upload(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (60, 60), (40, 80, 160)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ReelTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_reel_media_")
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
        self.charlie = User.objects.create_user(
            username="charlie", email="charlie@example.com", password=PASSWORD
        )

    def make_reel(self, author=None, caption="", name="reel.mp4", **kwargs):
        return Post.objects.create(
            author=author or self.alice,
            caption=caption,
            video=make_video_upload(name=name, **kwargs),
        )

    def make_photo(self, author=None, caption=""):
        return Post.objects.create(
            author=author or self.alice,
            caption=caption,
            image=make_photo_upload(),
        )

    def upload_reel(self, caption="", name="reel.mp4", content_type="video/mp4", content=None):
        self.client.force_login(self.alice)
        return self.client.post(
            reverse("reels:create"),
            {
                "caption": caption,
                "video": make_video_upload(
                    name=name, content_type=content_type, content=content
                ),
            },
        )


class ReelModelTests(ReelTestCase):
    def test_post_requires_at_least_one_media(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Post.objects.create(author=self.alice, caption="No media")

    def test_post_cannot_have_both_photo_and_video(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Post.objects.create(
                    author=self.alice,
                    image="posts/2026/12/photo.webp",
                    video="posts/videos/2026/12/reel.mp4",
                )

    def test_reel_upload_path_and_type_helpers(self):
        reel = self.make_reel(caption="Clip", name="clip.webm")
        self.assertTrue(reel.is_reel)
        self.assertEqual(reel.video_type, "video/webm")
        self.assertTrue(reel.video.name.startswith("posts/videos/"))
        self.assertTrue(reel.video.name.endswith(".webm"))
        self.assertNotIn("clip", reel.video.name)
        self.assertFalse(reel.image)
        self.assertTrue(os.path.exists(reel.video.path))

        mp4 = self.make_reel(caption="Mp4", name="clip.mp4")
        self.assertEqual(mp4.video_type, "video/mp4")
        self.assertTrue(mp4.video.name.endswith(".mp4"))

        fallback = post_video_upload_path(None, "clip.mov")
        self.assertTrue(fallback.startswith("posts/videos/"))
        self.assertTrue(fallback.endswith(".mp4"))

    def test_photo_post_still_has_no_video(self):
        photo = self.make_photo(caption="Still")
        self.assertFalse(photo.is_reel)
        self.assertFalse(photo.video)
        self.assertTrue(photo.image.name.startswith("posts/"))
        self.assertTrue(photo.image.name.endswith(".webp"))


class ReelUploadTests(ReelTestCase):
    def test_upload_requires_login(self):
        response = self.client.get(reverse("reels:create"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('reels:create')}",
        )
        response = self.client.post(
            reverse("reels:create"),
            {"caption": "x", "video": make_video_upload()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Post.objects.count(), 0)

    def test_create_get_renders_reel_form(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("reels:create"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "posts/reel_form.html")
        self.assertContains(response, "Create a reel")
        self.assertContains(response, "multipart/form-data")
        self.assertContains(response, 'name="video"')
        self.assertContains(response, 'name="caption"')
        self.assertNotContains(response, 'name="image"')
        self.assertContains(response, "MP4 or WebM")

    def test_upload_mp4_with_caption_succeeds(self):
        response = self.upload_reel(caption="  First reel  ")
        reel = Post.objects.get()
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(reel.author, self.alice)
        self.assertEqual(reel.caption, "First reel")
        self.assertFalse(reel.image)
        self.assertTrue(reel.video.name.startswith("posts/videos/"))
        self.assertTrue(reel.video.name.endswith(".mp4"))
        self.assertTrue(os.path.exists(reel.video.path))

    def test_upload_webm_without_caption_succeeds(self):
        response = self.upload_reel(
            name="clip.webm",
            content_type="video/webm",
            content=make_webm_bytes(),
        )
        reel = Post.objects.get()
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(reel.caption, "")
        self.assertTrue(reel.video.name.endswith(".webm"))
        self.assertEqual(reel.video_type, "video/webm")

    def test_video_is_required(self):
        self.client.force_login(self.alice)
        response = self.client.post(reverse("reels:create"), {"caption": "No video"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("video", response.context["form"].errors)
        self.assertEqual(Post.objects.count(), 0)

    def test_photo_upload_cannot_be_used_as_a_reel(self):
        response = self.upload_reel(
            name="fake.mp4",
            content_type="image/png",
            content=make_photo_upload().read(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("video", response.context["form"].errors)
        self.assertIn("valid MP4 or WebM", str(response.context["form"].errors["video"]))
        self.assertEqual(Post.objects.count(), 0)

    def test_rejects_unsupported_extension(self):
        response = self.upload_reel(
            name="clip.gif",
            content_type="image/gif",
            content=b"GIF89a" + b"\x00" * 20,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Unsupported video format", str(response.context["form"].errors["video"]))
        self.assertEqual(Post.objects.count(), 0)

    def test_rejects_mismatched_extension_and_content_type(self):
        response = self.upload_reel(
            name="clip.mp4", content_type="video/webm", content=make_mp4_bytes()
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "does not match its content type",
            str(response.context["form"].errors["video"]),
        )
        self.assertEqual(Post.objects.count(), 0)

    def test_rejects_corrupt_video(self):
        response = self.upload_reel(
            name="fake.mp4",
            content_type="video/mp4",
            content=b"<svg onload='alert(1)'></svg>",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("valid", str(response.context["form"].errors["video"]).lower())
        self.assertEqual(Post.objects.count(), 0)

    def test_rejects_video_over_twenty_five_megabytes(self):
        oversized = make_mp4_bytes() + b"\x00" * (25 * 1024 * 1024)
        response = self.upload_reel(name="huge.mp4", content=oversized)
        self.assertEqual(response.status_code, 200)
        self.assertIn("25 MB", str(response.context["form"].errors["video"]))
        self.assertEqual(Post.objects.count(), 0)

    def test_photo_upload_form_stays_photo_only(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:create"),
            {"caption": "Video where photo belongs", "video": make_video_upload()},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("image", response.context["form"].errors)
        self.assertEqual(Post.objects.count(), 0)


class ReelFeedTests(ReelTestCase):
    def test_viewer_is_public_and_excludes_photos(self):
        self.make_photo(caption="Photo only caption")
        older = self.make_reel(caption="Older caption")
        newer = self.make_reel(caption="Newer caption")

        response = self.client.get(reverse("reels:feed"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "posts/reels.html")
        self.assertContains(response, "Newer caption")
        self.assertNotContains(response, "Older caption")
        self.assertNotContains(response, "Photo only caption")
        self.assertEqual(response.context["reel"].pk, newer.pk)
        self.assertIsNone(response.context["newer_reel"])
        self.assertEqual(response.context["older_reel"].pk, older.pk)
        self.assertContains(
            response,
            f'data-reel-nav="older"',
        )
        self.assertContains(
            response,
            f'href="{reverse("reels:detail", args=[older.pk])}"',
        )

    def test_viewer_layout_media_and_controls(self):
        reel = self.make_reel(caption="Layout reel")
        response = self.client.get(reverse("reels:feed"))
        for needle in (
            'class="reels-viewer"',
            'class="reel-info"',
            'class="reel-player"',
            'class="reel-rail"',
            'class="reels-nav"',
            "data-reel-video",
            "data-reel-toggle",
            "data-reel-mute",
            'class="reel-mute-toggle is-muted"',
            'class="post-menu-panel reel-menu-panel"',
            f'data-share-url="{reverse("reels:detail", args=[reel.pk])}"',
            f'href="{reverse("posts:detail", args=[reel.pk])}"',
            f'href="{reverse("posts:detail", args=[reel.pk])}#comments"',
        ):
            self.assertContains(response, needle)
        self.assertContains(response, "Go to post")
        self.assertContains(response, "Copy link")

    def test_specific_reel_viewer_and_neighbor_navigation(self):
        oldest = self.make_reel(caption="Reel one")
        middle = self.make_reel(caption="Reel two")
        newest = self.make_reel(caption="Reel three")

        newest_response = self.client.get(
            reverse("reels:detail", args=[newest.pk])
        )
        self.assertEqual(newest_response.status_code, 200)
        self.assertEqual(newest_response.context["reel"].pk, newest.pk)
        self.assertIsNone(newest_response.context["newer_reel"])
        self.assertEqual(newest_response.context["older_reel"].pk, middle.pk)
        self.assertNotContains(newest_response, 'data-reel-nav="newer"')
        self.assertContains(newest_response, 'data-reel-nav="older"')

        middle_response = self.client.get(
            reverse("reels:detail", args=[middle.pk])
        )
        self.assertEqual(middle_response.context["newer_reel"].pk, newest.pk)
        self.assertEqual(middle_response.context["older_reel"].pk, oldest.pk)
        self.assertContains(middle_response, f'href="{reverse("reels:detail", args=[newest.pk])}"')
        self.assertContains(middle_response, f'href="{reverse("reels:detail", args=[oldest.pk])}"')

        oldest_response = self.client.get(
            reverse("reels:detail", args=[oldest.pk])
        )
        self.assertEqual(oldest_response.context["newer_reel"].pk, middle.pk)
        self.assertIsNone(oldest_response.context["older_reel"])
        self.assertContains(oldest_response, 'data-reel-nav="newer"')
        self.assertNotContains(oldest_response, 'data-reel-nav="older"')

    def test_reel_detail_rejects_photos_and_missing_posts(self):
        photo = self.make_photo(caption="Not a reel")
        self.assertEqual(
            self.client.get(reverse("reels:detail", args=[photo.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("reels:detail", args=[99999])).status_code,
            404,
        )

    def test_empty_state_for_anonymous_and_signed_in(self):
        self.make_photo(caption="Not a reel")
        response = self.client.get(reverse("reels:feed"))
        self.assertContains(response, "No reels yet")
        self.assertContains(response, "Log in to upload")
        self.assertNotContains(response, "Not a reel")

        self.client.force_login(self.alice)
        response = self.client.get(reverse("reels:feed"))
        self.assertContains(response, "No reels yet")
        self.assertContains(response, "Create a reel")

    def test_anonymous_feed_shows_video_and_login_cta_without_like_form(self):
        reel = self.make_reel(caption="Public reel")
        response = self.client.get(reverse("reels:feed"))
        self.assertContains(response, reel.video.url)
        self.assertContains(response, 'type="video/mp4"')
        self.assertContains(response, "Log in to post")
        self.assertContains(response, "data-reel-video")
        self.assertContains(response, "data-reel-toggle")
        self.assertContains(response, "data-reel-mute")
        self.assertContains(response, "muted")
        self.assertContains(response, "loop")
        self.assertContains(response, "playsinline")
        self.assertContains(response, "controls")
        self.assertContains(response, "js/reels.js")
        self.assertContains(response, 'class="reel-action reel-action--static"')
        self.assertContains(response, "Log in to save this reel")
        self.assertContains(response, "Log in to report")
        self.assertNotContains(response, "like-button")
        self.assertNotContains(response, "Edit reel")
        self.assertNotContains(response, "Delete reel")

    def test_viewer_shows_actions_like_state_mentions_and_menu(self):
        reel = self.make_reel(caption="Wave to @bob")
        like_post(self.bob, reel)
        SavedPost.objects.create(user=self.bob, post=reel)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("reels:feed"))
        self.assertContains(
            response,
            f'<span class="like-count reel-action-count" data-like-count="{reel.pk}">1</span>',
        )
        self.assertContains(response, 'data-action="unlike"')
        self.assertContains(response, "Remove from saved posts")
        self.assertContains(
            response, 'class="reel-action save-button is-saved"'
        )
        self.assertContains(response, f'{reverse("posts:detail", args=[reel.pk])}#comments')
        self.assertContains(response, "Report reel")
        self.assertContains(response, "Go to post")
        self.assertContains(response, "Copy link")
        self.assertContains(response, "Send in message")
        self.assertContains(response, "Message @alice")
        self.assertContains(response, "mention-link")
        self.assertContains(response, 'class="reel-follow-button follow-button"')
        self.assertContains(response, 'data-action="follow"')
        self.assertContains(response, ">Follow</button>")
        self.assertContains(response, reverse("accounts:profile_detail", args=["bob"]))
        self.assertNotContains(response, "Edit reel")
        self.assertNotContains(response, "Delete reel")

        Follow.objects.create(follower=self.bob, following=self.alice)
        following = self.client.get(reverse("reels:detail", args=[reel.pk]))
        self.assertContains(following, 'class="reel-follow-button follow-button"')
        self.assertContains(following, 'data-action="unfollow"')
        self.assertContains(following, ">Unfollow</button>")

        self.client.force_login(self.alice)
        owner_response = self.client.get(reverse("reels:feed"))
        self.assertContains(owner_response, "Edit reel")
        self.assertContains(owner_response, "Delete reel")
        self.assertContains(owner_response, "Go to post")
        self.assertNotContains(owner_response, "Report reel")
        self.assertNotContains(owner_response, "reel-follow-button")

    def test_home_feed_reels_open_viewer_and_photos_keep_detail(self):
        reel = self.make_reel(caption="Feed reel")
        photo = self.make_photo(caption="Feed photo")
        self.client.force_login(self.bob)
        home = self.client.get(reverse("core:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(
            home, f'href="{reverse("reels:detail", args=[reel.pk])}"'
        )
        self.assertContains(home, "post-reel-link")
        self.assertContains(home, "post-reel-preview")
        self.assertContains(home, "post-reel-play")
        self.assertContains(
            home, f'href="{reverse("posts:detail", args=[photo.pk])}"'
        )
        self.assertContains(home, 'class="post-image"')
        self.assertNotContains(home, 'class="post-video"')
        self.assertNotContains(home, "data-reel-video")

    def test_navigation_and_composers_link_to_reels(self):
        self.make_reel(caption="Nav reel")
        self.client.force_login(self.alice)
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, f'<a href="{reverse("reels:feed")}">Reels</a>')
        self.assertContains(home, f'class="mobile-tab" aria-label="Reels"')
        self.assertContains(home, f'href="{reverse("reels:create")}">Add reel</a>')
        self.assertContains(home, f'href="{reverse("reels:create")}">New reel</a>')

        feed = self.client.get(reverse("reels:feed"))
        self.assertContains(feed, f'href="{reverse("reels:create")}"')
        self.assertContains(feed, "New reel")

        self.client.logout()
        landing = self.client.get(reverse("core:landing"))
        self.assertContains(landing, f'<a href="{reverse("reels:feed")}">Reels</a>')
        self.assertContains(landing, f'class="mobile-tab" aria-label="Reels"')

    def test_reel_feed_query_count_is_flat(self):
        self.client.force_login(self.bob)

        def count_queries(number):
            for index in range(number):
                self.make_reel(caption=f"Query reel {number}-{index}")
            with CaptureQueriesContext(connection) as ctx:
                response = self.client.get(reverse("reels:feed"))
            self.assertEqual(response.status_code, 200)
            return len(ctx.captured_queries)

        self.assertEqual(count_queries(1), count_queries(3))


class ReelInteractionTests(ReelTestCase):
    def test_reel_can_be_liked_unliked_and_notifies_owner(self):
        reel = self.make_reel(caption="Like me")
        self.client.force_login(self.bob)
        response = self.client.post(reverse("posts:toggle_like", args=[reel.pk]))
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertTrue(PostLike.objects.filter(user=self.bob, post=reel).exists())
        notification = Notification.objects.get(
            recipient=self.alice,
            actor=self.bob,
            notification_type=Notification.Type.LIKE,
        )
        self.assertEqual(notification.post_id, reel.pk)

        feed = self.client.get(reverse("reels:feed"))
        self.assertContains(feed, 'data-action="unlike"')

        response = self.client.post(reverse("posts:toggle_like", args=[reel.pk]))
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertFalse(PostLike.objects.filter(user=self.bob, post=reel).exists())

    def test_reel_can_be_commented_on_detail(self):
        reel = self.make_reel(caption="Comment me")
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:add_comment", args=[reel.pk]), {"text": "Great reel"}
        )
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertTrue(Comment.objects.filter(post=reel, author=self.bob).exists())
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.alice,
                actor=self.bob,
                notification_type=Notification.Type.COMMENT,
                post=reel,
            ).exists()
        )
        detail = self.client.get(reel.get_absolute_url())
        self.assertContains(detail, "Great reel")
        self.assertContains(detail, "1 comments")
        self.assertContains(detail, "comment-form")

    def test_reel_can_be_saved_and_appears_in_saved_collection(self):
        reel = self.make_reel(caption="Save me")
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:toggle_save", args=[reel.pk]),
            {"next": reverse("reels:feed")},
        )
        self.assertRedirects(response, reverse("reels:feed"), fetch_redirect_response=False)
        self.assertTrue(SavedPost.objects.filter(user=self.bob, post=reel).exists())

        saved = self.client.get(reverse("accounts:saved_posts"))
        self.assertEqual(saved.status_code, 200)
        self.assertContains(saved, reel.video.url)
        self.assertContains(saved, "photo-tile-video-badge")

    def test_detail_renders_video_branch_and_owner_labels(self):
        reel = self.make_reel(caption="Detail reel")
        anonymous = self.client.get(reel.get_absolute_url())
        self.assertEqual(anonymous.status_code, 200)
        self.assertContains(anonymous, "post-reel-link")
        self.assertContains(anonymous, "post-reel-preview")
        self.assertContains(
            anonymous, f'href="{reverse("reels:detail", args=[reel.pk])}"'
        )
        self.assertContains(anonymous, reel.video.url)
        self.assertNotContains(anonymous, "post-image-link")
        self.assertNotContains(anonymous, "Edit reel")
        self.assertNotContains(anonymous, "Delete reel")

        self.client.force_login(self.alice)
        owner = self.client.get(reel.get_absolute_url())
        self.assertContains(owner, "Edit reel")
        self.assertContains(owner, "Delete reel")


class ReelEditDeleteTests(ReelTestCase):
    def test_edit_form_only_changes_caption_and_keeps_video(self):
        reel = self.make_reel(caption="Before")
        video_name = reel.video.name
        self.client.force_login(self.alice)

        form_page = self.client.get(reverse("posts:edit", args=[reel.pk]))
        self.assertEqual(form_page.status_code, 200)
        self.assertTemplateUsed(form_page, "posts/reel_form.html")
        self.assertContains(form_page, "Edit reel")
        self.assertContains(form_page, "Current reel")
        self.assertContains(form_page, reel.video.url)
        self.assertNotContains(form_page, 'name="video"')

        response = self.client.post(
            reverse("posts:edit", args=[reel.pk]),
            {"caption": "  After  ", "video": make_video_upload(name="replacement.webm")},
            follow=True,
        )
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        self.assertContains(response, "Your reel has been updated.")
        reel.refresh_from_db()
        self.assertEqual(reel.caption, "After")
        self.assertEqual(reel.video.name, video_name)

    def test_edit_forbidden_for_other_user(self):
        reel = self.make_reel(caption="Owner only")
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.get(reverse("posts:edit", args=[reel.pk])).status_code, 403
        )
        response = self.client.post(
            reverse("posts:edit", args=[reel.pk]), {"caption": "Hijacked"}
        )
        self.assertEqual(response.status_code, 403)
        reel.refresh_from_db()
        self.assertEqual(reel.caption, "Owner only")

    def test_delete_confirmation_shows_video_preview(self):
        reel = self.make_reel(caption="To delete")
        self.client.force_login(self.alice)
        response = self.client.get(reverse("posts:delete", args=[reel.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delete this reel?")
        self.assertContains(response, "This permanently removes the reel")
        self.assertContains(response, "post-preview--video")
        self.assertContains(response, reel.video.url)
        self.assertTrue(Post.objects.filter(pk=reel.pk).exists())

    def test_delete_removes_reel_record_and_video_file(self):
        reel = self.make_reel(caption="Remove me")
        video_path = reel.video.path
        self.assertTrue(os.path.exists(video_path))
        self.client.force_login(self.alice)
        profile_url = reverse("accounts:profile_detail", args=["alice"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("posts:delete", args=[reel.pk]), follow=True
            )
        self.assertRedirects(response, profile_url, fetch_redirect_response=False)
        self.assertContains(response, "Your reel has been deleted.")
        self.assertFalse(Post.objects.filter(pk=reel.pk).exists())
        self.assertFalse(os.path.exists(video_path))

    def test_photo_delete_still_removes_image_file(self):
        photo = self.make_photo(caption="Photo delete")
        image_path = photo.image.path
        self.client.force_login(self.alice)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("posts:delete", args=[photo.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Post.objects.filter(pk=photo.pk).exists())
        self.assertFalse(os.path.exists(image_path))


class ReelRenderIntegrationTests(ReelTestCase):
    def test_profiles_discover_and_saved_pages_render_reel_tiles(self):
        reel = self.make_reel(caption="Grid reel")

        for url in (
            reverse("accounts:profile_detail", args=["alice"]),
            reverse("social:profile_detail", args=["alice"]),
            reverse("social:user_search") + "?tab=photos",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertContains(response, reel.video.url)
            self.assertContains(response, "photo-tile-video-badge")
            self.assertContains(
                response, f'href="{reverse("reels:detail", args=[reel.pk])}"'
            )

        SavedPost.objects.create(user=self.alice, post=reel)
        self.client.force_login(self.alice)
        saved = self.client.get(reverse("accounts:saved_posts"))
        self.assertEqual(saved.status_code, 200)
        self.assertContains(saved, reel.video.url)
        self.assertContains(saved, "photo-tile-video-badge")
        self.assertContains(
            saved, f'href="{reverse("reels:detail", args=[reel.pk])}"'
        )

    def test_profile_hover_card_renders_reel_thumb(self):
        reel = self.make_reel(caption="Hover reel")
        response = self.client.get(reverse("social:profile_card", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "profile-hover-thumb--video")
        self.assertContains(response, reel.video.url)
        self.assertContains(response, "profile-hover-thumb-play")
        self.assertContains(
            response, f'href="{reverse("reels:detail", args=[reel.pk])}"'
        )

    def test_notification_list_renders_reel_thumbnail(self):
        reel = self.make_reel(caption="Notify reel")
        like_post(self.bob, reel)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "notification-thumb--video")
        self.assertContains(response, reel.video.url)
        self.assertContains(response, "liked your reel.")

    def test_report_form_renders_reel_target_and_submits(self):
        reel = self.make_reel(caption="Report reel")
        self.client.force_login(self.bob)
        response = self.client.get(reverse("core:report_post", args=[reel.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reported reel")
        self.assertContains(response, "report-target-thumb--video")
        self.assertContains(response, reel.video.url)

        response = self.client.post(
            reverse("core:report_post", args=[reel.pk]),
            {"reason": ContentReport.Reason.SPAM, "details": "Spam reel"},
        )
        self.assertRedirects(response, reel.get_absolute_url(), fetch_redirect_response=False)
        report = ContentReport.objects.get(reporter=self.bob, post=reel)
        self.assertEqual(report.reported_user, self.alice)

    def test_shared_reel_previews_in_chat_share_sheet_and_poll(self):
        reel = self.make_reel(caption="Share reel")
        conversation = get_or_create_conversation(self.alice, self.bob)
        message = send_post_message(conversation, self.alice, reel)
        payload = message_payload(message, self.bob)
        self.assertEqual(payload["post"]["video_url"], reel.video.url)
        self.assertEqual(payload["post"]["image_url"], "")
        self.assertTrue(payload["post"]["is_reel"])
        self.assertEqual(payload["post"]["url"], reel.get_absolute_url())

        self.client.force_login(self.bob)
        sheet = self.client.get(reverse("chat:share"), {"post": reel.pk})
        self.assertEqual(sheet.status_code, 200)
        self.assertContains(sheet, "share-post-preview-video")
        self.assertContains(sheet, reel.video.url)
        self.assertContains(sheet, "Share reel")

        thread = self.client.get(reverse("chat:thread", args=[conversation.pk]))
        self.assertEqual(thread.status_code, 200)
        self.assertContains(thread, reel.video.url)
        self.assertContains(thread, "chat-shared-post-play")

        poll = self.client.get(
            reverse("chat:poll", args=[conversation.pk]), {"after": 0}
        )
        self.assertEqual(poll.status_code, 200)
        self.assertEqual(
            poll.json()["messages"][0]["post"]["video_url"], reel.video.url
        )
        self.assertTrue(poll.json()["messages"][0]["post"]["is_reel"])

        self.client.force_login(self.alice)
        json_share = self.client.post(
            reverse("chat:share"),
            {"post": reel.pk, "username": "bob"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(json_share.status_code, 201)
        self.assertEqual(
            json_share.json()["message"]["post"]["video_url"], reel.video.url
        )
        self.assertEqual(Message.objects.filter(post=reel).count(), 2)

    def test_admin_preview_supports_reels(self):
        admin_user = User.objects.create_superuser(
            username="reeladmin", email="reeladmin@example.com", password=PASSWORD
        )
        reel = self.make_reel(caption="Admin reel")
        self.client.force_login(admin_user)
        changelist = self.client.get(reverse("admin:posts_post_changelist"))
        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, "Reel preview")
        change = self.client.get(reverse("admin:posts_post_change", args=[reel.pk]))
        self.assertEqual(change.status_code, 200)
        self.assertContains(change, "Reel preview")
