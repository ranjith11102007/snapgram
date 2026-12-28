"""Tests for SNAPGRAM admin registrations, reports, and CSV exports."""

import csv
import io

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from apps.chat.models import Conversation, Message
from apps.core.admin_reports import REPORT_EXPORTS, _safe_cell
from apps.core.models import ContentReport
from apps.notifications.models import Notification
from apps.posts.models import Comment, Post, PostLike
from apps.social.models import Follow
from apps.stories.models import Story, StoryItem, StoryReaction, StoryReply, StoryView

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


class AdminTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password=PASSWORD,
        )
        self.alice = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password=PASSWORD,
        )
        self.bob = User.objects.create_user(
            username="bob",
            email="bob@example.com",
            password=PASSWORD,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password=PASSWORD,
            is_staff=True,
        )
        self.post = Post.objects.create(
            author=self.alice,
            caption="Admin report photo caption",
            image="posts/2026/12/photo.webp",
        )
        self.comment = Comment.objects.create(
            post=self.post,
            author=self.bob,
            text="A useful comment",
        )
        self.like = PostLike.objects.create(user=self.alice, post=self.post)
        self.follow = Follow.objects.create(follower=self.alice, following=self.bob)
        self.notification = Notification.objects.create(
            recipient=self.alice,
            actor=self.bob,
            notification_type=Notification.Type.LIKE,
            post=self.post,
        )
        self.story = Story.objects.create(
            author=self.alice,
            expires_at=Story.new_expiry(),
        )
        self.story_item = StoryItem.objects.create(
            story=self.story,
            image="stories/2026/12/item.webp",
            position=0,
        )
        self.story_view = StoryView.objects.create(story=self.story, viewer=self.bob)
        self.story_reaction = StoryReaction.objects.create(
            story=self.story,
            actor=self.bob,
            emoji="\U0001f525",
        )
        self.story_reply = StoryReply.objects.create(
            story=self.story,
            actor=self.bob,
            text="Nice story",
        )
        first, second = sorted((self.alice, self.bob), key=lambda user: user.pk)
        self.conversation = Conversation.objects.create(user_a=first, user_b=second)
        self.message = Message.objects.create(
            conversation=self.conversation,
            sender=self.alice,
            text="Private message body",
        )
        self.content_report = ContentReport.objects.create(
            reporter=self.bob,
            reported_user=self.alice,
            post=self.post,
            reason=ContentReport.Reason.SPAM,
            details="Looks like spam",
        )


class AdminRegistrationTests(AdminTestCase):
    def test_all_models_are_registered(self):
        expected = {
            Group,
            User,
            self.alice.profile.__class__,
            Post,
            PostLike,
            Comment,
            Follow,
            Notification,
            Story,
            StoryItem,
            StoryView,
            StoryReaction,
            StoryReply,
            Conversation,
            Message,
            ContentReport,
        }
        self.assertTrue(expected.issubset(set(admin.site._registry)))

    def test_every_registered_model_has_configured_changelist(self):
        self.client.force_login(self.admin)
        for model in admin.site._registry:
            url = reverse(
                f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist"
            )
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_sample_change_pages_render(self):
        self.client.force_login(self.admin)
        urls = [
            reverse("admin:accounts_user_change", args=[self.alice.pk]),
            reverse("admin:accounts_profile_change", args=[self.alice.profile.pk]),
            reverse("admin:posts_post_change", args=[self.post.pk]),
            reverse("admin:posts_comment_change", args=[self.comment.pk]),
            reverse("admin:posts_postlike_change", args=[self.like.pk]),
            reverse("admin:social_follow_change", args=[self.follow.pk]),
            reverse(
                "admin:notifications_notification_change",
                args=[self.notification.pk],
            ),
            reverse("admin:stories_story_change", args=[self.story.pk]),
            reverse("admin:stories_storyitem_change", args=[self.story_item.pk]),
            reverse("admin:stories_storyview_change", args=[self.story_view.pk]),
            reverse(
                "admin:stories_storyreaction_change",
                args=[self.story_reaction.pk],
            ),
            reverse("admin:stories_storyreply_change", args=[self.story_reply.pk]),
            reverse("admin:chat_conversation_change", args=[self.conversation.pk]),
            reverse("admin:chat_message_change", args=[self.message.pk]),
            reverse(
                "admin:core_contentreport_change",
                args=[self.content_report.pk],
            ),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)


class AdminIndexReportsTests(AdminTestCase):
    def test_admin_index_links_reports_and_branding(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SNAPGRAM administration")
        self.assertContains(response, reverse("admin:reports"))
        self.assertContains(response, "Reports &amp; CSV exports")

    def test_reports_page_lists_every_export_for_staff(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:reports"))
        self.assertEqual(response.status_code, 200)
        for key in REPORT_EXPORTS:
            self.assertContains(response, reverse("admin:report_export", args=[key]))
        self.assertContains(response, "snapgram-users.csv")
        self.assertContains(response, "snapgram-posts.csv")

    def test_reports_require_staff_login(self):
        response = self.client.get(reverse("admin:reports"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("admin:login"), response.url)

        self.client.force_login(self.alice)
        response = self.client.get(reverse("admin:reports"))
        self.assertEqual(response.status_code, 302)

        response = self.client.get(
            reverse("admin:report_export", args=["users"])
        )
        self.assertEqual(response.status_code, 302)

    def test_unknown_report_returns_404(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:report_export", args=["nope"]))
        self.assertEqual(response.status_code, 404)


class ReportExportTests(AdminTestCase):
    def _csv_rows(self, key):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:report_export", args=[key]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn(f"snapgram-{key}-", response["Content-Disposition"])
        self.assertIn(".csv", response["Content-Disposition"])
        return list(csv.reader(io.StringIO(response.content.decode("utf-8"))))

    def test_every_csv_export_has_headers(self):
        for key in REPORT_EXPORTS:
            with self.subTest(key=key):
                rows = self._csv_rows(key)
                self.assertGreaterEqual(len(rows), 1)
                self.assertTrue(rows[0])

    def test_users_csv_excludes_password_hashes(self):
        rows = self._csv_rows("users")
        self.assertEqual(
            rows[0],
            [
                "id",
                "username",
                "email",
                "is_active",
                "is_staff",
                "is_superuser",
                "date_joined",
                "last_login",
            ],
        )
        body = "\n".join(",".join(row) for row in rows)
        self.assertNotIn("password", body.lower())
        self.assertNotIn(self.alice.password, body)
        self.assertIn("alice@example.com", body)

    def test_posts_csv_includes_counts(self):
        rows = self._csv_rows("posts")
        self.assertIn("Admin report photo caption", rows[1][2])
        self.assertEqual(rows[1][-2:], ["1", "1"])

    def test_chats_csv_excludes_message_text(self):
        rows = self._csv_rows("chats")
        body = "\n".join(",".join(row) for row in rows)
        self.assertNotIn("Private message body", body)
        self.assertEqual(rows[1][3], "1")

    def test_csv_neutralises_spreadsheet_formulas(self):
        self.assertEqual(_safe_cell("=SUM(1,1)"), "'=SUM(1,1)")
        self.assertEqual(_safe_cell("+cmd"), "'+cmd")
        self.assertEqual(_safe_cell("@handle"), "'@handle")
        self.assertEqual(_safe_cell("-1"), "'-1")
        self.assertEqual(_safe_cell("safe text"), "safe text")
        self.assertEqual(_safe_cell(True), "true")
        self.assertEqual(_safe_cell(None), "")

        Post.objects.create(
            author=self.bob,
            caption="=IMPORTXML(A1)",
            image="posts/2026/12/formula.webp",
        )
        rows = self._csv_rows("posts")
        self.assertTrue(any(row[2] == "'=IMPORTXML(A1)" for row in rows[1:]))
