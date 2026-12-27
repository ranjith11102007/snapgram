"""Phase 6 tests: in-app notifications and read-state actions."""

import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from apps.notifications.models import Notification
from apps.posts.models import Post, PostLike
from apps.social.models import Follow
from apps.posts.services import create_comment, like_post
from apps.social.services import follow_user

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_image_upload(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (60, 60), (40, 80, 160)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class NotificationTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_notif_media_")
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
        self.alice.profile.display_name = "Alice Rivera"
        self.alice.profile.save()
        self.post = Post.objects.create(
            author=self.alice, caption="Sunset", image=make_image_upload()
        )


class NotificationCreationTests(NotificationTestCase):
    def test_follow_creates_notification_for_recipient_only(self):
        follow_user(self.bob, self.alice)
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.alice)
        self.assertEqual(notification.actor, self.bob)
        self.assertEqual(notification.notification_type, Notification.Type.FOLLOW)
        self.assertIsNone(notification.post)
        self.assertFalse(notification.is_read)
        self.assertIsNotNone(notification.created_at)
        self.assertEqual(notification.target_url, self.bob.get_absolute_url())

    def test_like_creates_notification_for_post_author_only(self):
        like_post(self.bob, self.post)
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.alice)
        self.assertEqual(notification.actor, self.bob)
        self.assertEqual(notification.notification_type, Notification.Type.LIKE)
        self.assertEqual(notification.post, self.post)
        self.assertEqual(notification.target_url, self.post.get_absolute_url())

    def test_comment_creates_notification_for_post_author_only(self):
        comment, created = create_comment(self.bob, self.post, "Nice photo!")
        self.assertTrue(created)
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.alice)
        self.assertEqual(notification.actor, self.bob)
        self.assertEqual(notification.notification_type, Notification.Type.COMMENT)
        self.assertEqual(notification.post, self.post)
        self.assertEqual(notification.comment, comment)

    def test_self_actions_never_create_notifications(self):
        with self.assertRaises(ValueError):
            follow_user(self.alice, self.alice)
        like, created = like_post(self.alice, self.post)
        self.assertTrue(created)
        self.assertEqual(like.user, self.alice)
        self.assertEqual(PostLike.objects.count(), 1)
        comment, created = create_comment(self.alice, self.post, "My own comment")
        self.assertTrue(created)
        self.assertEqual(Notification.objects.count(), 0)

    def test_duplicate_follow_notification_prevented(self):
        follow_user(self.bob, self.alice)
        follow_user(self.bob, self.alice)
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.alice,
                actor=self.bob,
                notification_type=Notification.Type.FOLLOW,
            ).count(),
            1,
        )

    def test_duplicate_like_notification_prevented(self):
        self.client.force_login(self.bob)
        url = reverse("posts:toggle_like", args=[self.post.pk])
        self.client.post(url, {"action": "like"})
        self.client.post(url, {"action": "like"})
        self.assertEqual(PostLike.objects.count(), 1)
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.Type.LIKE
            ).count(),
            1,
        )

    def test_distinct_comments_create_distinct_notifications(self):
        create_comment(self.bob, self.post, "First comment")
        create_comment(self.bob, self.post, "Second comment")
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.Type.COMMENT
            ).count(),
            2,
        )

    def test_notification_history_preserved_on_unfollow(self):
        self.client.force_login(self.bob)
        url = reverse("social:toggle_follow", args=["alice"])
        self.client.post(url)
        self.assertEqual(Notification.objects.count(), 1)
        self.client.post(url)
        self.assertFalse(Follow.objects.exists())
        self.assertEqual(Notification.objects.count(), 1)

    def test_notification_history_preserved_on_unlike(self):
        self.client.force_login(self.bob)
        url = reverse("posts:toggle_like", args=[self.post.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(PostLike.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 1)

    def test_notification_history_preserved_on_comment_delete_and_post_delete(self):
        comment, _ = create_comment(self.bob, self.post, "Will be deleted")
        notification = Notification.objects.get()
        comment.delete()
        notification.refresh_from_db()
        self.assertEqual(Notification.objects.count(), 1)
        self.assertIsNone(notification.comment)
        self.assertEqual(notification.post, self.post)

        self.post.delete()
        notification.refresh_from_db()
        self.assertEqual(Notification.objects.count(), 1)
        self.assertIsNone(notification.post)
        self.assertEqual(notification.target_url, self.bob.get_absolute_url())

    def test_self_notification_blocked_at_database_level(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Notification.objects.create(
                    recipient=self.alice,
                    actor=self.alice,
                    notification_type=Notification.Type.FOLLOW,
                )


class NotificationInterfaceTests(NotificationTestCase):
    def setUp(self):
        super().setUp()
        follow_user(self.bob, self.alice)
        like_post(self.bob, self.post)
        self.comment_notification = create_comment(self.bob, self.post, "Great shot")[0]
        self.notifications = list(Notification.objects.all())

    def test_list_requires_login(self):
        response = self.client.get(reverse("notifications:list"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('notifications:list')}",
        )

    def test_list_shows_notifications_and_targets(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notifications")
        self.assertContains(response, "started following you")
        self.assertContains(response, "liked your post")
        self.assertContains(response, "commented on your post")
        self.assertContains(response, self.bob.get_absolute_url())
        self.assertContains(response, self.post.get_absolute_url())

    def test_read_and_unread_are_visually_distinguished(self):
        notification = self.notifications[0]
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        self.client.force_login(self.alice)
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "notification-item--read")
        self.assertContains(response, "notification-item--unread")
        self.assertEqual(response.context["unread_count"], 2)

    def test_unread_count_shown_in_navigation(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'aria-label="Unread notifications">3<')
        self.client.logout()
        anonymous = self.client.get(reverse("core:home"))
        self.assertRedirects(
            anonymous,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )
        landing = self.client.get(reverse("core:home"), follow=True)
        self.assertNotContains(landing, "Unread notifications")

    def test_mark_individual_notification_as_read(self):
        notification = self.notifications[0]
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("notifications:mark_read", args=[notification.pk]),
            {"next": notification.target_url},
        )
        self.assertRedirects(response, notification.target_url)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertIsNotNone(notification.read_at)
        self.assertEqual(Notification.objects.filter(recipient=self.alice, is_read=False).count(), 2)

    def test_mark_all_notifications_as_read(self):
        self.client.force_login(self.alice)
        response = self.client.post(reverse("notifications:mark_all_read"))
        self.assertRedirects(response, reverse("notifications:list"))
        self.assertEqual(
            Notification.objects.filter(recipient=self.alice, is_read=False).count(), 0
        )
        self.client.get(reverse("core:home"))
        self.assertContains(self.client.get(reverse("notifications:list")), "0 unread")

    def test_list_pagination(self):
        for i in range(12):
            actor = User.objects.create_user(
                username=f"viewer{i}", email=f"viewer{i}@example.com", password=PASSWORD
            )
            Notification.objects.create(
                recipient=self.alice,
                actor=actor,
                notification_type=Notification.Type.FOLLOW,
            )
        self.client.force_login(self.alice)
        page1 = self.client.get(reverse("notifications:list"))
        self.assertEqual(len(page1.context["notifications"]), 10)
        self.assertTrue(page1.context["page_obj"].has_next())
        page2 = self.client.get(reverse("notifications:list"), {"page": 2})
        self.assertEqual(len(page2.context["notifications"]), 5)

    def test_empty_state_for_user_without_notifications(self):
        self.client.force_login(self.bob)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You're all caught up")

    def test_notification_query_count_is_flat_as_notifications_grow(self):
        self.client.force_login(self.alice)
        actors = [
            User.objects.create_user(
                username=f"perf{i}",
                email=f"perf{i}@example.com",
                password=PASSWORD,
            )
            for i in range(15)
        ]

        def count_queries(total):
            Notification.objects.filter(recipient=self.alice).delete()
            for actor in actors[:total]:
                Notification.objects.create(
                    recipient=self.alice,
                    actor=actor,
                    notification_type=Notification.Type.FOLLOW,
                )
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(reverse("notifications:list"))
            return len(ctx.captured_queries)

        self.assertEqual(count_queries(2), count_queries(15))

    def test_other_users_notifications_not_listed(self):
        like_post(self.charlie, self.post)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(len(response.context["notifications"]), 0)


class NotificationSecurityTests(NotificationTestCase):
    def setUp(self):
        super().setUp()
        follow_user(self.bob, self.alice)
        self.notification = Notification.objects.get()

    def test_mark_read_requires_login(self):
        response = self.client.post(
            reverse("notifications:mark_read", args=[self.notification.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Notification.objects.get(pk=self.notification.pk).is_read)

    def test_mark_all_read_requires_login(self):
        response = self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Notification.objects.filter(is_read=False).count(), 1)

    def test_only_owner_can_mark_notification_read(self):
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("notifications:mark_read", args=[self.notification.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.notification.refresh_from_db()
        self.assertFalse(self.notification.is_read)

    def test_mark_all_read_only_affects_own_notifications(self):
        # Charlie follows Bob so Bob has an unread notification of his own.
        follow_user(self.charlie, self.bob)
        self.client.force_login(self.bob)
        self.client.post(reverse("notifications:mark_all_read"))
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.bob, actor=self.charlie, is_read=True
            ).exists()
        )
        self.assertFalse(Notification.objects.get(pk=self.notification.pk).is_read)

    def test_state_changing_actions_require_post(self):
        self.client.force_login(self.alice)
        self.assertEqual(
            self.client.get(
                reverse("notifications:mark_read", args=[self.notification.pk])
            ).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("notifications:mark_all_read")).status_code, 405
        )

    def test_csrf_protection_on_notification_actions(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        self.assertEqual(
            csrf_client.post(
                reverse("notifications:mark_read", args=[self.notification.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            csrf_client.post(reverse("notifications:mark_all_read")).status_code, 403
        )
        self.assertFalse(Notification.objects.get(pk=self.notification.pk).is_read)

    def test_unsafe_next_redirect_ignored(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("notifications:mark_read", args=[self.notification.pk]),
            {"next": "https://evil.example.com/"},
        )
        self.assertRedirects(response, reverse("notifications:list"))
