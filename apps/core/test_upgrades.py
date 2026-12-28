"""Tests for feed polish, profile performance, and abuse report moderation."""

import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.core.models import ContentReport
from apps.core.templatetags.snapgram_tags import mentionize
from apps.posts.models import Comment, Post, PostLike, SavedPost

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def image_upload(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (60, 60), (40, 80, 160)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class UpgradeBaseTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_upgrade_media_")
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
        self.admin = User.objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password=PASSWORD,
        )

    def make_post(self, author, caption="Photo caption"):
        return Post.objects.create(
            author=author, caption=caption, image=image_upload()
        )


class FeedPolishTests(UpgradeBaseTestCase):
    def test_mentionize_links_usernames_and_escapes_input(self):
        profile_url = reverse("accounts:profile_detail", args=["bob"])
        rendered = str(
            mentionize("Hi @bob.\nEmail a@b.com <script>alert(1)</script>")
        )
        self.assertIn(
            f'<a class="mention-link" href="{profile_url}">@bob</a>.', rendered
        )
        self.assertIn("<br>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn(f'href="{reverse("accounts:profile_detail", args=["b.com"])}"', rendered)

    def test_feed_card_shows_comment_count_and_linked_mentions(self):
        post = self.make_post(self.bob, "Out with @alice today")
        Comment.objects.create(post=post, author=self.alice, text="First")
        Comment.objects.create(post=post, author=self.bob, text="Second")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'data-comment-count="{post.pk}">2</span>',
        )
        self.assertContains(response, 'aria-label="View comments (2)"')
        profile_url = reverse("accounts:profile_detail", args=["alice"])
        self.assertContains(
            response,
            f'<a class="mention-link" href="{profile_url}">@alice</a>',
        )

    def test_post_detail_mentions_and_more_comments_count(self):
        post = self.make_post(self.bob, "Detail photo")
        for i in range(12):
            Comment.objects.create(
                post=post,
                author=self.alice,
                text=f"Comment {i} for @bob",
            )
        self.client.force_login(self.alice)
        response = self.client.get(reverse("posts:detail", args=[post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["comment_count"], 12)
        self.assertContains(response, "and 2 more comments")
        profile_url = reverse("accounts:profile_detail", args=["bob"])
        self.assertContains(
            response,
            f'<a class="mention-link" href="{profile_url}">@bob</a>',
        )

    def test_profile_and_discover_queries_stay_flat_as_posts_grow(self):
        post = self.make_post(self.bob, "Profile state photo")
        PostLike.objects.create(user=self.alice, post=post)
        Comment.objects.create(post=post, author=self.alice, text="Nice")
        SavedPost.objects.create(user=self.alice, post=post)
        self.client.force_login(self.alice)

        profile_url = reverse("accounts:profile_detail", args=["bob"])
        response = self.client.get(profile_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Profile state photo")
        profile_post = response.context["posts"][0]
        self.assertEqual(profile_post.like_count, 1)
        self.assertEqual(profile_post.comment_count, 1)

        discover_url = reverse("social:user_search")

        def count_queries(url):
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(url)
            return len(ctx.captured_queries)

        profile_baseline = count_queries(profile_url)
        discover_baseline = count_queries(discover_url)
        for i in range(8):
            self.make_post(self.bob, f"Extra profile photo {i}")
        self.assertEqual(count_queries(profile_url), profile_baseline)
        self.assertEqual(count_queries(discover_url), discover_baseline)

    def test_report_menu_links_show_only_for_other_authors(self):
        post = self.make_post(self.bob, "Reportable")
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(
            response, reverse("core:report_post", args=[post.pk])
        )
        self.assertNotContains(
            response, reverse("core:report_user", args=["alice"])
        )

        self.client.force_login(self.bob)
        own_feed = self.client.get(reverse("core:home"))
        self.assertNotContains(
            own_feed, reverse("core:report_post", args=[post.pk])
        )

        profile = self.client.get(reverse("accounts:profile_detail", args=["alice"]))
        self.assertContains(
            profile, reverse("core:report_user", args=["alice"])
        )

        self.client.logout()
        anon_profile = self.client.get(
            reverse("accounts:profile_detail", args=["bob"])
        )
        self.assertNotContains(
            anon_profile, reverse("core:report_user", args=["bob"])
        )


class ReportSubmissionTests(UpgradeBaseTestCase):
    def setUp(self):
        super().setUp()
        self.post = self.make_post(self.bob, "Reported post caption")

    def test_report_routes_require_login(self):
        for url in (
            reverse("core:report_post", args=[self.post.pk]),
            reverse("core:report_user", args=["bob"]),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response["Location"])

    def test_report_post_creates_report_and_prevents_active_duplicates(self):
        self.client.force_login(self.alice)
        url = reverse("core:report_post", args=[self.post.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Report post")
        self.assertContains(page, "Reported post")

        response = self.client.post(
            url,
            {"reason": ContentReport.Reason.SPAM, "details": "  Fake offer  "},
        )
        self.assertRedirects(response, reverse("posts:detail", args=[self.post.pk]))
        report = ContentReport.objects.get()
        self.assertEqual(report.reporter, self.alice)
        self.assertEqual(report.reported_user, self.bob)
        self.assertEqual(report.post, self.post)
        self.assertEqual(report.reason, ContentReport.Reason.SPAM)
        self.assertEqual(report.details, "Fake offer")
        self.assertEqual(report.status, ContentReport.Status.OPEN)

        duplicate = self.client.post(
            url,
            {"reason": ContentReport.Reason.HARASSMENT, "details": "Again"},
        )
        self.assertRedirects(duplicate, reverse("posts:detail", args=[self.post.pk]))
        self.assertEqual(ContentReport.objects.count(), 1)

    def test_resolved_report_can_be_reported_again(self):
        old = ContentReport.objects.create(
            reporter=self.alice,
            reported_user=self.bob,
            post=self.post,
            reason=ContentReport.Reason.SPAM,
            status=ContentReport.Status.RESOLVED,
        )
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("core:report_post", args=[self.post.pk]),
            {"reason": ContentReport.Reason.OTHER, "details": "New issue"},
        )
        self.assertRedirects(response, reverse("posts:detail", args=[self.post.pk]))
        self.assertEqual(ContentReport.objects.count(), 2)
        self.assertNotEqual(ContentReport.objects.exclude(pk=old.pk).get().status, old.status)

    def test_report_post_rejects_self_and_requires_details_for_other(self):
        self.client.force_login(self.bob)
        own = self.client.post(
            reverse("core:report_post", args=[self.post.pk]),
            {"reason": ContentReport.Reason.SPAM},
        )
        self.assertRedirects(own, reverse("posts:detail", args=[self.post.pk]))
        self.assertFalse(ContentReport.objects.exists())

        self.client.force_login(self.alice)
        invalid = self.client.post(
            reverse("core:report_post", args=[self.post.pk]),
            {"reason": ContentReport.Reason.OTHER, "details": "   "},
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertIn("details", invalid.context["form"].errors)
        self.assertFalse(ContentReport.objects.exists())

    def test_report_user_creates_user_only_report_and_rejects_self(self):
        self.client.force_login(self.alice)
        url = reverse("core:report_user", args=["bob"])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Reported account")

        response = self.client.post(
            url, {"reason": ContentReport.Reason.IMPERSONATION, "details": ""}
        )
        self.assertRedirects(
            response, reverse("accounts:profile_detail", args=["bob"])
        )
        report = ContentReport.objects.get()
        self.assertIsNone(report.post)
        self.assertEqual(report.reported_user, self.bob)
        self.assertEqual(report.reason, ContentReport.Reason.IMPERSONATION)

        self.client.force_login(self.bob)
        own = self.client.post(
            reverse("core:report_user", args=["bob"]),
            {"reason": ContentReport.Reason.SPAM},
        )
        self.assertRedirects(
            own, reverse("accounts:profile_detail", args=["bob"])
        )
        self.assertEqual(ContentReport.objects.count(), 1)

    def test_report_requires_csrf_when_enforced(self):
        from django.test import Client

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        response = csrf_client.post(
            reverse("core:report_post", args=[self.post.pk]),
            {"reason": ContentReport.Reason.SPAM},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ContentReport.objects.exists())


class ModerationAdminTests(UpgradeBaseTestCase):
    def setUp(self):
        super().setUp()
        self.post = self.make_post(self.bob, "Moderation target post")
        self.report = ContentReport.objects.create(
            reporter=self.alice,
            reported_user=self.bob,
            post=self.post,
            reason=ContentReport.Reason.HARASSMENT,
            details="Unkind caption",
        )
        self.user_report = ContentReport.objects.create(
            reporter=self.alice,
            reported_user=self.bob,
            reason=ContentReport.Reason.IMPERSONATION,
        )

    def test_admin_index_and_reports_page_link_to_moderation_queue(self):
        self.client.force_login(self.admin)
        changelist_url = reverse("admin:core_contentreport_changelist")

        index = self.client.get(reverse("admin:index"))
        self.assertEqual(index.status_code, 200)
        self.assertContains(index, "Moderation queue")
        self.assertContains(index, "User abuse reports")
        self.assertContains(index, changelist_url)
        self.assertContains(index, "2 open reports need review")
        self.assertEqual(index.context["open_abuse_report_count"], 2)

        reports = self.client.get(reverse("admin:reports"))
        self.assertEqual(reports.status_code, 200)
        self.assertContains(reports, changelist_url)

    def test_moderation_changelist_lists_filters_and_searches_reports(self):
        self.client.force_login(self.admin)
        url = reverse("admin:core_contentreport_changelist")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Post #{} by @bob".format(self.post.pk))
        self.assertContains(response, "Harassment or bullying")
        self.assertContains(response, "Fake account or impersonation")

        filtered = self.client.get(url, {"status__exact": "open", "reason__exact": "harassment"})
        self.assertEqual(filtered.status_code, 200)
        self.assertContains(filtered, "Unkind caption")
        self.assertEqual(filtered.context["cl"].result_count, 1)
        self.assertEqual(
            list(filtered.context["cl"].result_list), [self.report]
        )

        searched = self.client.get(url, {"q": "Unkind"})
        self.assertEqual(searched.status_code, 200)
        self.assertContains(searched, "Post #{} by @bob".format(self.post.pk))

    def test_report_change_page_renders_target_link_and_metadata(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("admin:core_contentreport_change", args=[self.report.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Open reported post")
        self.assertContains(
            response, reverse("posts:detail", args=[self.post.pk])
        )
        self.assertContains(response, "Unkind caption")

    def test_bulk_actions_update_status_reviewer_and_timestamp(self):
        self.client.force_login(self.admin)
        url = reverse("admin:core_contentreport_changelist")

        for action, expected_status, report in (
            ("mark_resolved", ContentReport.Status.RESOLVED, self.report),
            ("mark_dismissed", ContentReport.Status.DISMISSED, self.user_report),
        ):
            response = self.client.post(
                url,
                {
                    "action": action,
                    "_selected_action": [str(report.pk)],
                    "select_across": "0",
                    "index": "0",
                },
            )
            self.assertEqual(response.status_code, 302)
            report.refresh_from_db()
            self.assertEqual(report.status, expected_status)
            self.assertEqual(report.reviewed_by, self.admin)
            self.assertIsNotNone(report.reviewed_at)

        response = self.client.post(
            url,
            {
                "action": "mark_reviewing",
                "_selected_action": [str(self.report.pk)],
                "select_across": "0",
                "index": "0",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, ContentReport.Status.REVIEWING)
        self.assertEqual(self.report.reviewed_by, self.admin)
        self.assertIsNotNone(self.report.reviewed_at)

    def test_report_detail_save_sets_reviewer_for_non_open_status(self):
        self.client.force_login(self.admin)
        url = reverse("admin:core_contentreport_change", args=[self.report.pk])
        response = self.client.post(
            url,
            {
                "reason": self.report.reason,
                "details": self.report.details,
                "status": ContentReport.Status.RESOLVED,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, ContentReport.Status.RESOLVED)
        self.assertEqual(self.report.reviewed_by, self.admin)
        self.assertIsNotNone(self.report.reviewed_at)

    def test_deleted_target_keeps_report_visible_in_admin(self):
        self.post.delete()
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("admin:core_contentreport_changelist")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unkind caption")
