"""Phase 2 tests: post creation, image validation, editing, deletion, display."""

import io
import os
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.notifications.models import Notification

from .models import Post, Comment, PostLike, SavedPost

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_image_bytes(fmt="PNG", size=(120, 120), color=(40, 80, 160)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def make_image_upload(name="photo.png", fmt="PNG", size=(120, 120), content=None):
    data = content if content is not None else make_image_bytes(fmt, size)
    return SimpleUploadedFile(name, data, content_type=f"image/{fmt.lower()}")


def make_comment_text(index):
    return f"This is a test comment {index}"


class PostTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_post_media_")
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

    def create_post(self, caption="", name="test.png"):
        """Create a post as alice and return the redirect response (302)."""
        self.client.force_login(self.alice)
        image = make_image_upload(name)
        response = self.client.post(
            reverse("posts:create"),
            {"caption": caption, "image": image},
            follow=False,
        )
        return response


class PostCreationTests(PostTestCase):
    def test_create_requires_login(self):
        response = self.client.get(reverse("posts:create"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('posts:create')}",
        )
        response = self.client.post(
            reverse("posts:create"), {"caption": "x", "image": make_image_upload()}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Post.objects.count(), 0)

    def test_create_get_renders_form(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("posts:create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create a post")

    def test_create_with_caption_succeeds(self):
        response = self.create_post(caption="  Sunset over the sea  ")
        post = Post.objects.get()
        self.assertRedirects(response, post.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(post.author, self.alice)
        self.assertEqual(post.caption, "Sunset over the sea")
        self.assertTrue(post.image.name.startswith("posts/"))
        self.assertTrue(post.image.name.endswith(".webp"))
        self.assertTrue(os.path.exists(post.image.path))
        with Image.open(post.image.path) as stored:
            self.assertEqual(stored.format, "WEBP")

    def test_caption_is_optional(self):
        response = self.create_post(caption="")
        post = Post.objects.get()
        self.assertRedirects(response, post.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(post.caption, "")
        self.assertTrue(post.image)

    def test_image_is_required(self):
        self.client.force_login(self.alice)
        response = self.client.post(reverse("posts:create"), {"caption": "No photo"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("image", response.context["form"].errors)
        self.assertEqual(Post.objects.count(), 0)

    def test_unique_filenames_for_identical_uploads(self):
        first = self.create_post(name="same.png")
        second = self.create_post(name="same.png")
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        posts = list(Post.objects.all())
        self.assertEqual(len(posts), 2)
        self.assertNotEqual(posts[0].image.name, posts[1].image.name)
        self.assertNotIn("same", posts[0].image.name)

    def test_newest_first_ordering(self):
        self.create_post(caption="First")
        self.create_post(caption="Second")
        self.create_post(caption="Third")
        self.assertEqual(
            list(Post.objects.values_list("caption", flat=True)),
            ["Third", "Second", "First"],
        )

    def test_timestamps_are_set(self):
        self.create_post()
        post = Post.objects.get()
        self.assertIsNotNone(post.created_at)
        self.assertIsNotNone(post.updated_at)


class PostImageValidationTests(PostTestCase):
    def assert_rejected(self, upload, expected_text=None):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:create"), {"caption": "Test", "image": upload}
        )
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("image", errors)
        if expected_text:
            self.assertIn(expected_text, str(errors["image"]))
        self.assertEqual(Post.objects.count(), 0)

    def test_rejects_gif(self):
        self.assert_rejected(
            make_image_upload("anim.gif", "GIF"), "Unsupported image format"
        )

    def test_rejects_corrupt_file_with_image_extension(self):
        self.assert_rejected(
            make_image_upload("fake.png", content=b"<svg onload='alert(1)'></svg>"),
            "valid",
        )

    def test_rejects_file_over_five_megabytes(self):
        self.assert_rejected(
            make_image_upload("huge.png", content=b"x" * (5 * 1024 * 1024 + 1)),
            "5 MB",
        )

    def test_rejects_excessive_dimensions(self):
        self.assert_rejected(
            make_image_upload("wide.png", "PNG", (6001, 100)), "dimensions"
        )

    def test_downscales_large_image_and_strips_exif(self):
        exif = Image.Exif()
        exif[0x010E] = "Private camera metadata"
        buffer = io.BytesIO()
        Image.new("RGB", (2000, 1200), (10, 20, 30)).save(buffer, format="JPEG", exif=exif)

        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:create"),
            {
                "caption": "Large",
                "image": SimpleUploadedFile(
                    "large.jpg", buffer.getvalue(), content_type="image/jpeg"
                ),
            },
        )
        post = Post.objects.get()
        self.assertRedirects(response, post.get_absolute_url(), fetch_redirect_response=False)
        with Image.open(post.image.path) as stored:
            self.assertEqual(stored.format, "WEBP")
            self.assertEqual(stored.size, (1600, 960))
            self.assertIsNone(stored.info.get("exif"))

    def test_accepts_transparent_png(self):
        buffer = io.BytesIO()
        Image.new("RGBA", (80, 80), (200, 100, 50, 128)).save(buffer, format="PNG")
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:create"),
            {
                "caption": "Transparent",
                "image": SimpleUploadedFile(
                    "alpha.png", buffer.getvalue(), content_type="image/png"
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get()
        with Image.open(post.image.path) as stored:
            self.assertEqual(stored.mode, "RGB")
            self.assertEqual(stored.size, (80, 80))


class PostEditTests(PostTestCase):
    def setUp(self):
        super().setUp()
        self.post = Post.objects.create(
            author=self.alice,
            caption="Original caption",
            image=make_image_upload("original.png"),
        )

    def test_edit_requires_login(self):
        response = self.client.get(reverse("posts:edit", args=[self.post.pk]))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('posts:edit', args=[self.post.pk])}",
        )

    def test_get_edit_renders_owner_form(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("posts:edit", args=[self.post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edit post")

    def test_edit_caption_only_keeps_image(self):
        self.client.force_login(self.alice)
        old_name = self.post.image.name
        response = self.client.post(
            reverse("posts:edit", args=[self.post.pk]),
            {"caption": "  Updated caption  "},
        )
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.post.refresh_from_db()
        self.assertEqual(self.post.caption, "Updated caption")
        self.assertEqual(self.post.image.name, old_name)
        self.assertTrue(os.path.exists(self.post.image.path))

    def test_edit_replaces_image_and_deletes_old_file(self):
        self.client.force_login(self.alice)
        old_path = self.post.image.path
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("posts:edit", args=[self.post.pk]),
                {
                    "caption": "New photo",
                    "image": make_image_upload("replacement.jpg", "JPEG"),
                },
            )
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.post.refresh_from_db()
        self.assertNotEqual(self.post.image.name, old_path.replace(self.temp_media + os.sep, ""))
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(self.post.image.path))
        self.assertEqual(self.post.caption, "New photo")

    def test_edit_rejects_invalid_replacement_and_preserves_original(self):
        self.client.force_login(self.alice)
        old_path = self.post.image.path
        response = self.client.post(
            reverse("posts:edit", args=[self.post.pk]),
            {"caption": "Changed", "image": make_image_upload("bad.gif", "GIF")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("image", response.context["form"].errors)
        self.post.refresh_from_db()
        self.assertEqual(self.post.caption, "Original caption")
        self.assertTrue(os.path.exists(old_path))

    def test_edit_forbidden_for_other_user(self):
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.get(reverse("posts:edit", args=[self.post.pk])).status_code, 403
        )
        response = self.client.post(
            reverse("posts:edit", args=[self.post.pk]),
            {"caption": "Hijacked", "image": make_image_upload()},
        )
        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.caption, "Original caption")

    def test_edit_returns_404_for_missing_post(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("posts:edit", args=[99999])).status_code, 404)


class PostDeleteTests(PostTestCase):
    def setUp(self):
        super().setUp()
        self.post = Post.objects.create(
            author=self.alice,
            caption="To be deleted",
            image=make_image_upload("delete.png"),
        )

    def test_delete_requires_login(self):
        response = self.client.post(reverse("posts:delete", args=[self.post.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_delete_confirmation_get_does_not_delete(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("posts:delete", args=[self.post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delete this post?")
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_delete_post_removes_record_and_file(self):
        self.client.force_login(self.alice)
        image_path = self.post.image.path
        profile_url = reverse("accounts:profile_detail", args=["alice"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("posts:delete", args=[self.post.pk]))
        self.assertRedirects(response, profile_url, fetch_redirect_response=False)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())
        self.assertFalse(os.path.exists(image_path))

    def test_delete_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        response = csrf_client.post(reverse("posts:delete", args=[self.post.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_delete_forbidden_for_other_user(self):
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.get(reverse("posts:delete", args=[self.post.pk])).status_code, 403
        )
        response = self.client.post(reverse("posts:delete", args=[self.post.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())


class PostDisplayTests(PostTestCase):
    def setUp(self):
        super().setUp()
        self.alice.profile.display_name = "Alice Rivera"
        self.alice.profile.save()
        self.post = Post.objects.create(
            author=self.alice,
            caption="Morning light",
            image=make_image_upload("morning.png"),
        )

    def test_public_detail_viewable_while_anonymous(self):
        response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alice Rivera")
        self.assertContains(response, "@alice")
        self.assertContains(response, "Morning light")
        self.assertContains(response, self.post.image.url)
        self.assertContains(response, self.post.created_at.strftime("%b"))
        self.assertNotContains(response, "Edit post")
        self.assertNotContains(response, "Delete post")

    def test_owner_sees_post_actions_on_detail(self):
        self.client.force_login(self.alice)
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "Edit post")
        self.assertContains(response, "Delete post")

    def test_other_user_does_not_see_post_actions(self):
        self.client.force_login(self.bob)
        response = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(response, "Edit post")
        self.assertNotContains(response, "Delete post")

    def test_detail_returns_404_for_missing_post(self):
        self.assertEqual(self.client.get(reverse("posts:detail", args=[99999])).status_code, 404)

    def test_profile_displays_posts_newest_first_and_empty_state(self):
        profile_url = reverse("accounts:profile_detail", args=["bob"])
        response = self.client.get(profile_url)
        self.assertContains(response, "hasn't shared any photos yet")

        Post.objects.create(
            author=self.bob, caption="Older", image=make_image_upload("old.png")
        )
        Post.objects.create(
            author=self.bob, caption="Newer", image=make_image_upload("new.png")
        )
        response = self.client.get(profile_url)
        self.assertEqual(response.status_code, 200)
        self.assertLess(response.content.index(b"Newer"), response.content.index(b"Older"))
        self.assertNotContains(response, "hasn't shared any photos yet")

    def test_owner_empty_state_offers_create_link(self):
        self.client.force_login(self.bob)
        response = self.client.get(reverse("accounts:profile_detail", args=["bob"]))
        self.assertContains(response, "Share your first photo!")
        self.assertContains(response, reverse("posts:create"))

    def test_caption_and_display_name_are_escaped(self):
        self.post.caption = "<script>alert('xss')</script>"
        self.post.save()
        self.alice.profile.display_name = "<b>Alice</b>"
        self.alice.profile.save()

        for url in (self.post.get_absolute_url(), reverse("accounts:profile_detail", args=["alice"])):
            response = self.client.get(url)
            self.assertNotContains(response, "<script>alert('xss')</script>")
            self.assertNotContains(response, "<b>Alice</b>")
            self.assertContains(response, "&lt;script&gt;")

    # ---- Phase 5: Like & Comment tests ----

    def test_like_requires_login(self):
        """Anonymous users cannot like posts."""
        response = self.client.post(
            reverse("posts:toggle_like", args=[self.post.pk]),
        )
        self.assertEqual(response.status_code, 302)

    def test_like_success(self):
        """Authenticated users can like a post."""
        self.client.force_login(self.bob)
        response = self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.assertTrue(PostLike.objects.filter(user=self.bob, post=self.post).exists())
        self.assertEqual(self.post.likes.count(), 1)
        # Bob's liked state should be True
        self.assertTrue(self.post.likes.filter(user=self.bob).exists())

    def test_unlike_success(self):
        """Authenticated users can unlike a post."""
        # First like
        self.client.force_login(self.bob)
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        # Unlike
        response = self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.assertFalse(PostLike.objects.filter(user=self.bob, post=self.post).exists())
        self.assertEqual(self.post.likes.count(), 0)

    def test_duplicate_like_prevented(self):
        """Liking twice creates only one like record."""
        self.client.force_login(self.bob)
        # Explicit like action is idempotent (no duplicate, no toggle-off).
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]), {"action": "like"})
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]), {"action": "like"})
        self.assertEqual(PostLike.objects.filter(user=self.bob, post=self.post).count(), 1)
        self.assertEqual(self.post.likes.count(), 1)

    def test_self_like_allowed_and_never_self_notifies(self):
        """Users can like and unlike their own posts like any other post."""
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:toggle_like", args=[self.post.pk]),
        )
        self.assertRedirects(
            response, self.post.get_absolute_url(), fetch_redirect_response=False
        )
        self.assertEqual(
            PostLike.objects.filter(user=self.alice, post=self.post).count(), 1
        )
        self.assertEqual(self.post.likes.count(), 1)
        self.assertFalse(
            Notification.objects.filter(
                recipient=self.alice,
                actor=self.alice,
                notification_type=Notification.Type.LIKE,
            ).exists()
        )

        response = self.client.post(
            reverse("posts:toggle_like", args=[self.post.pk]),
        )
        self.assertRedirects(
            response, self.post.get_absolute_url(), fetch_redirect_response=False
        )
        self.assertFalse(
            PostLike.objects.filter(user=self.alice, post=self.post).exists()
        )
        self.assertEqual(self.post.likes.count(), 0)

    def test_comment_requires_authentication(self):
        """Anonymous users cannot comment (form hidden)."""
        # Anonymous user should see comments but not the form
        response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        # Should not see the comment form textarea
        self.assertNotContains(response, 'name="text"')
        # Should see the comment count (0)
        self.assertContains(response, "0 comments")

    def test_comment_by_user_other_than_owner(self):
        """Any authenticated user can comment, not just the post owner."""
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:add_comment", args=[self.post.pk]),
            {"text": make_comment_text(1)},
        )
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(Comment.objects.count(), 1)
        comment = Comment.objects.get()
        self.assertEqual(comment.author, self.bob)
        self.assertEqual(comment.post, self.post)
        self.assertEqual(comment.text, "This is a test comment 1")

    def test_comment_empty_text_rejected(self):
        """Empty comment text should be rejected."""
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:add_comment", args=[self.post.pk]),
            {"text": ""},
        )
        self.assertEqual(response.status_code, 302)  # Redirects back with error
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_too_long_rejected(self):
        """Comment exceeding max length should be rejected."""
        long_text = "A" * 1001
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:add_comment", args=[self.post.pk]),
            {"text": long_text},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_edit_own_only(self):
        """Only the comment author can edit their comment."""
        self.client.force_login(self.bob)
        # Create a comment
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Original comment"})
        # Get the comment
        comment = Comment.objects.get(author=self.bob, post=self.post)
        # Bob edits his own comment
        response = self.client.post(
            reverse("posts:comment_edit", args=[self.post.pk, comment.pk]),
            {"text": "Edited comment"},
        )
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        comment.refresh_from_db()
        self.assertEqual(comment.text, "Edited comment")

    def test_comment_edit_other_user_forbidden(self):
        """Other users cannot edit someone else's comment."""
        # Alice creates a comment
        self.client.force_login(self.alice)
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Alice's comment"})
        comment = Comment.objects.get(author=self.alice, post=self.post)
        # Bob tries to edit Alice's comment
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:comment_edit", args=[self.post.pk, comment.pk]),
            {"text": "Hijacked"},
        )
        self.assertEqual(response.status_code, 302)  # Redirects back
        comment.refresh_from_db()
        self.assertEqual(comment.text, "Alice's comment")  # Should not change

    def test_comment_delete_own_only(self):
        """Only the comment author can delete their comment."""
        self.client.force_login(self.bob)
        # Create a comment
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Comment to delete"})
        comment = Comment.objects.get(author=self.bob, post=self.post)
        # Bob deletes his own comment
        response = self.client.post(
            reverse("posts:comment_delete", args=[self.post.pk, comment.pk]),
        )
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_delete_other_user_forbidden(self):
        """Other users cannot delete someone else's comment."""
        # Alice creates a comment
        self.client.force_login(self.alice)
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Alice's comment"})
        comment = Comment.objects.get(author=self.alice, post=self.post)
        # Bob tries to delete Alice's comment
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("posts:comment_delete", args=[self.post.pk, comment.pk]),
        )
        self.assertEqual(response.status_code, 302)  # Redirects back
        comment.refresh_from_db()
        self.assertEqual(comment.text, "Alice's comment")  # Should not be deleted
        self.assertEqual(Comment.objects.count(), 1)

    def test_comment_display_order(self):
        """Comments should be displayed newest-first."""
        self.client.force_login(self.bob)
        # Post two comments
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "First comment"})
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Second comment"})
        # Check order in response
        response = self.client.get(self.post.get_absolute_url())
        comment_texts = [c.text for c in response.context["post"].comments.all()]
        # Newest should be first
        self.assertEqual(comment_texts[0], "Second comment")
        self.assertEqual(comment_texts[1], "First comment")

    def test_csrf_protection_on_like(self):
        """CSRF-protected POST for like action."""
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.bob)
        response = csrf_client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        # Should fail CSRF check
        self.assertEqual(response.status_code, 403)

    def test_csrf_protection_on_comment(self):
        """CSRF-protected POST for comment action."""
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.bob)
        response = csrf_client.post(
            reverse("posts:add_comment", args=[self.post.pk]),
            {"text": "Test comment"},
        )
        self.assertEqual(response.status_code, 403)

    def test_like_count_updated_after_action(self):
        """Like count should update correctly after like/unlike."""
        self.client.force_login(self.bob)
        # Initial like
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        self.assertEqual(self.post.likes.count(), 1)
        # Unlike
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        self.assertEqual(self.post.likes.count(), 0)
        # Like from charlie
        self.client.force_login(self.charlie)
        self.client.post(reverse("posts:toggle_like", args=[self.post.pk]))
        self.assertEqual(self.post.likes.count(), 1)

    def test_comment_author_displayed_on_detail(self):
        """Comment author should be displayed on post detail."""
        self.client.force_login(self.bob)
        self.client.post(reverse("posts:add_comment", args=[self.post.pk]), {"text": "Test comment"})
        comment = Comment.objects.get(author=self.bob, post=self.post)
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "@bob")
        self.assertContains(response, "Test comment")


class PostLikeAjaxTests(PostTestCase):
    def setUp(self):
        super().setUp()
        self.post = Post.objects.create(
            author=self.alice,
            caption="Double tap target",
            image=make_image_upload("double-tap.png"),
        )
        self.like_url = reverse("posts:toggle_like", args=[self.post.pk])

    def post_like(self, action=None):
        data = {"action": action} if action is not None else {}
        return self.client.post(
            self.like_url,
            data,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

    def test_ajax_like_returns_json_and_updates_count(self):
        self.client.force_login(self.bob)
        response = self.post_like("like")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "ok": True,
                "post_id": self.post.pk,
                "liked": True,
                "like_count": 1,
                "action": "unlike",
            },
        )
        self.assertTrue(
            PostLike.objects.filter(user=self.bob, post=self.post).exists()
        )

    def test_repeated_like_action_is_idempotent(self):
        self.client.force_login(self.bob)
        first = self.post_like("like")
        second = self.post_like("like")

        self.assertTrue(first.json()["liked"])
        self.assertEqual(second.json()["liked"], True)
        self.assertEqual(second.json()["like_count"], 1)
        self.assertEqual(
            PostLike.objects.filter(user=self.bob, post=self.post).count(), 1
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.alice,
                actor=self.bob,
                post=self.post,
                notification_type=Notification.Type.LIKE,
            ).count(),
            1,
        )

    def test_ajax_unlike_returns_json_and_removes_like(self):
        self.client.force_login(self.bob)
        self.post_like("like")
        response = self.post_like("unlike")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["liked"])
        self.assertEqual(data["like_count"], 0)
        self.assertEqual(data["action"], "like")
        self.assertFalse(
            PostLike.objects.filter(user=self.bob, post=self.post).exists()
        )

    def test_ajax_without_action_toggles_like(self):
        self.client.force_login(self.bob)
        first = self.post_like()
        second = self.post_like()

        self.assertTrue(first.json()["liked"])
        self.assertEqual(first.json()["like_count"], 1)
        self.assertFalse(second.json()["liked"])
        self.assertEqual(second.json()["like_count"], 0)

    def test_ajax_like_requires_login(self):
        response = self.post_like("like")

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertFalse(PostLike.objects.filter(post=self.post).exists())

    def test_json_accept_header_returns_json(self):
        self.client.force_login(self.bob)
        response = self.client.post(
            self.like_url,
            {"action": "like"},
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertTrue(response.json()["liked"])

    def test_post_markup_supports_double_tap_and_live_like_state(self):
        self.client.force_login(self.bob)
        for url in (self.post.get_absolute_url(), reverse("core:home")):
            response = self.client.get(url)
            self.assertContains(response, f'class="post-image-link"')
            self.assertContains(response, f'data-post-id="{self.post.pk}"')
            self.assertContains(response, f'data-like-count="{self.post.pk}"')
            self.assertContains(response, "like-icon--outline")
            self.assertContains(response, "like-icon--filled")


class SavedPostTests(PostTestCase):
    def setUp(self):
        super().setUp()
        self.alice_post = Post.objects.create(
            author=self.alice,
            caption="Alice private photo",
            image=make_image_upload("alice-save.png"),
        )
        self.bob_post = Post.objects.create(
            author=self.bob,
            caption="Bob private photo",
            image=make_image_upload("bob-save.png"),
        )

    def test_save_requires_login(self):
        response = self.client.post(
            reverse("posts:toggle_save", args=[self.bob_post.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
        self.assertFalse(SavedPost.objects.exists())

    def test_save_and_unsave_toggle(self):
        self.client.force_login(self.alice)
        url = reverse("posts:toggle_save", args=[self.bob_post.pk])

        response = self.client.post(url)
        self.assertRedirects(
            response, self.bob_post.get_absolute_url(), fetch_redirect_response=False
        )
        self.assertTrue(
            SavedPost.objects.filter(user=self.alice, post=self.bob_post).exists()
        )
        detail = self.client.get(self.bob_post.get_absolute_url())
        self.assertContains(detail, "Remove from saved posts")
        self.assertContains(detail, "is-saved")

        response = self.client.post(url, {"next": reverse("accounts:saved_posts")})
        self.assertRedirects(
            response, reverse("accounts:saved_posts"), fetch_redirect_response=False
        )
        self.assertFalse(
            SavedPost.objects.filter(user=self.alice, post=self.bob_post).exists()
        )

    def test_save_ignores_unsafe_next(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("posts:toggle_save", args=[self.bob_post.pk]),
            {"next": "https://evil.example/"},
        )
        self.assertRedirects(
            response, self.bob_post.get_absolute_url(), fetch_redirect_response=False
        )
        self.assertTrue(SavedPost.objects.filter(user=self.alice).exists())

    def test_save_requires_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        response = csrf_client.post(
            reverse("posts:toggle_save", args=[self.bob_post.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(SavedPost.objects.exists())

    def test_saved_collection_is_private_and_lists_only_own_saves(self):
        SavedPost.objects.create(user=self.alice, post=self.bob_post)
        SavedPost.objects.create(user=self.bob, post=self.alice_post)

        anon = self.client.get(reverse("accounts:saved_posts"))
        self.assertRedirects(
            anon,
            f"{reverse('accounts:login')}?next={reverse('accounts:saved_posts')}",
        )

        self.client.force_login(self.alice)
        response = self.client.get(reverse("accounts:saved_posts"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "posts/saved.html")
        self.assertContains(response, "Saved posts")
        self.assertContains(response, "Bob private photo")
        self.assertNotContains(response, "Alice private photo")
        self.assertContains(
            response, reverse("posts:detail", args=[self.bob_post.pk])
        )

    def test_home_feed_reflects_saved_state(self):
        SavedPost.objects.create(user=self.alice, post=self.bob_post)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Remove from saved posts")
        saved_post = next(
            post for post in response.context["posts"] if post.pk == self.bob_post.pk
        )
        self.assertTrue(saved_post.user_saved)
        other_post = next(
            post for post in response.context["posts"] if post.pk == self.alice_post.pk
        )
        self.assertFalse(other_post.user_saved)

        self.client.logout()
        anonymous = self.client.get(reverse("core:home"))
        self.assertRedirects(
            anonymous,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )
        landing = self.client.get(reverse("core:home"), follow=True)
        self.assertNotContains(landing, "Remove from saved posts")
        self.assertNotContains(landing, "Save post")

    def test_owner_profile_saved_tab_and_non_owner_privacy(self):
        SavedPost.objects.create(user=self.alice, post=self.alice_post)
        SavedPost.objects.create(user=self.alice, post=self.bob_post)

        self.client.force_login(self.alice)
        response = self.client.get(
            reverse("accounts:profile_detail", args=["alice"]), {"tab": "saved"}
        )
        self.assertEqual(response.context["active_tab"], "saved")
        self.assertContains(response, "Saved posts")
        self.assertContains(response, "Alice private photo")
        self.assertContains(response, "Bob private photo")
        content = response.content.decode()
        self.assertLess(
            content.index("Bob private photo"), content.index("Alice private photo")
        )

        self.client.force_login(self.bob)
        other = self.client.get(
            reverse("accounts:profile_detail", args=["alice"]), {"tab": "saved"}
        )
        self.assertEqual(other.context["active_tab"], "posts")
        self.assertContains(other, "Alice private photo")
        self.assertNotContains(other, "Bob private photo")
        self.assertEqual(other.content.decode().count("profile-tab-count"), 1)

    def test_saved_post_is_unique_per_user(self):
        SavedPost.objects.create(user=self.alice, post=self.bob_post)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SavedPost.objects.create(user=self.alice, post=self.bob_post)
