"""Phase 3 tests: home feed, pagination, profile collections, navigation."""

import io
import shutil
import tempfile

from config.checks import check_production_configuration
from config.settings.base import parse_database_url
from config.urls import admin_urlpatterns
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.notifications.models import Notification
from apps.posts.models import Comment, Post, PostLike
from apps.social.models import Follow
from apps.social.services import follow_user

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def image_upload(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (60, 60), (40, 80, 160)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class FeedTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_feed_media_")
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
        self.alice.profile.display_name = "Alice Rivera"
        self.alice.profile.save()

    def make_post(self, author, caption):
        return Post.objects.create(
            author=author, caption=caption, image=image_upload(f"{caption}.png")
        )


class HomeFeedTests(FeedTestCase):
    def test_home_loads_for_authenticated_and_redirects_anonymous(self):
        anonymous = self.client.get(reverse("core:home"))
        self.assertRedirects(
            anonymous,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )

        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Latest photos")
        self.assertContains(response, reverse("core:home"))

    def test_posts_from_all_users_newest_first(self):
        first = self.make_post(self.alice, "First photo")
        second = self.make_post(self.bob, "Second photo")
        third = self.make_post(self.alice, "Third photo")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context["posts"]), [third, second, first]
        )
        content = response.content.decode()
        self.assertLess(content.index("Third photo"), content.index("Second photo"))
        self.assertLess(content.index("Second photo"), content.index("First photo"))
        self.assertContains(response, "Alice Rivera")
        self.assertContains(response, "@bob")

    def test_author_and_post_links(self):
        post = self.make_post(self.alice, "Linked photo")
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        profile_url = reverse("accounts:profile_detail", args=["alice"])
        detail_url = post.get_absolute_url()
        self.assertContains(response, f'href="{profile_url}"')
        self.assertContains(response, f'href="{detail_url}"')
        self.assertContains(response, "View post")
        self.assertContains(response, post.image.url)

    def test_pagination_shows_ten_per_page(self):
        posts = [self.make_post(self.alice, f"Post {i}") for i in range(12)]
        expected_newest_first = list(reversed(posts))
        self.client.force_login(self.alice)

        page1 = self.client.get(reverse("core:home"))
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(list(page1.context["posts"]), expected_newest_first[:10])
        self.assertTrue(page1.context["page_obj"].has_next())
        self.assertFalse(page1.context["page_obj"].has_previous())
        self.assertContains(page1, 'href="?page=2"')

        page2 = self.client.get(reverse("core:home"), {"page": 2})
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(list(page2.context["posts"]), expected_newest_first[10:])
        self.assertFalse(page2.context["page_obj"].has_next())
        self.assertTrue(page2.context["page_obj"].has_previous())
        self.assertContains(page2, 'href="?page=1"')
        self.assertContains(page2, "Page 2 of 2")

    def test_invalid_page_numbers_fall_back_gracefully(self):
        self.make_post(self.alice, "Only photo")
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"), {"page": "not-a-number"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 1)

        response = self.client.get(reverse("core:home"), {"page": 999})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 1)

    def test_anonymous_visitor_does_not_see_empty_feed(self):
        response = self.client.get(reverse("core:home"))
        self.assertRedirects(
            response,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )

    def test_empty_feed_invites_authenticated_user_to_create_first_post(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "No posts yet")
        self.assertContains(response, "Create your first post")
        self.assertContains(response, reverse("posts:create"))

    def test_query_count_is_flat_as_posts_grow(self):
        self.client.force_login(self.alice)

        def count_queries(num_posts):
            for i in range(num_posts):
                self.make_post(self.alice, f"Query post {i}")
            # Constant queries beyond the two feed queries: active stories,
            # plus the unread notification count, unread chat count,
            # unseen-story nav badge, liked IDs, viewer profile, and bounded
            # suggested users. None scale with the number of posts.
            with self.assertNumQueries(11) as ctx:
                self.client.get(reverse("core:home"))
            return len(ctx.captured_queries)

        self.assertEqual(count_queries(2), count_queries(15))

    def test_health_check_preserved(self):
        response = self.client.get(reverse("core:health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_feed_shows_like_count_and_liked_state(self):
        post = self.make_post(self.alice, "Liked photo")
        self.client.force_login(self.bob)
        self.client.post(reverse("posts:toggle_like", args=[post.pk]))
        response = self.client.get(reverse("core:home"))
        self.assertContains(
            response,
            f'<span class="like-count small-count" data-like-count="{post.pk}">1</span>',
        )
        self.assertContains(response, 'data-action="unlike"')

        self.client.force_login(self.alice)
        viewer_response = self.client.get(reverse("core:home"))
        self.assertContains(
            viewer_response,
            f'<span class="like-count small-count" data-like-count="{post.pk}">1</span>',
        )
        self.assertContains(viewer_response, 'data-action="like"')


class ProfileCollectionAndNavigationTests(FeedTestCase):
    def test_profile_posts_paginate_and_exclude_other_authors(self):
        for i in range(12):
            self.make_post(self.alice, f"Alice {i}")
        self.make_post(self.bob, "Bob only")

        url = reverse("accounts:profile_detail", args=["alice"])
        page1 = self.client.get(url)
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(page1.context["page_obj"].paginator.count, 12)
        self.assertEqual(len(page1.context["posts"]), 10)
        self.assertNotContains(page1, "Bob only")
        self.assertContains(page1, "Posts")
        self.assertContains(page1, 'href="?page=2"')

        page2 = self.client.get(url, {"page": 2})
        self.assertEqual(len(page2.context["posts"]), 2)

    def test_own_profile_shortcut_still_redirects(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("accounts:own_profile"))
        self.assertRedirects(
            response, reverse("accounts:profile_detail", args=["alice"])
        )

    def test_navigation_home_link_points_to_root(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, '<a href="/">Home</a>')
        self.assertContains(response, '<a class="brand" href="/">SNAPGRAM</a>')

    def test_login_redirects_to_home_feed(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "alice", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_registration_redirects_to_home_feed(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "New User",
                "username": "newuser",
                "email": "newuser@example.com",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)


class DeploymentConfigurationTests(TestCase):
    """Phase 7: Render configuration helpers and production safety checks."""

    def test_database_url_parsing_for_render(self):
        parsed = parse_database_url(
            "postgresql://snap_user:p%40ss%23word@dpg-abc.oregon-postgres.render.com:5432/snapgram_db"
        )
        self.assertEqual(parsed["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(parsed["NAME"], "snapgram_db")
        self.assertEqual(parsed["USER"], "snap_user")
        self.assertEqual(parsed["PASSWORD"], "p@ss#word")
        self.assertEqual(parsed["HOST"], "dpg-abc.oregon-postgres.render.com")
        self.assertEqual(parsed["PORT"], "5432")
        self.assertEqual(parsed["OPTIONS"], {"sslmode": "require"})

    def test_database_url_local_default_and_sslmode_override(self):
        local = parse_database_url("postgres://dev:secret@localhost:5433/snapgram")
        self.assertEqual(local["HOST"], "localhost")
        self.assertEqual(local["PORT"], "5433")
        self.assertEqual(local["OPTIONS"], {"sslmode": "disable"})

        explicit = parse_database_url(
            "postgresql://u:p@dpg-abc.render.com:5432/db?sslmode=prefer"
        )
        self.assertEqual(explicit["OPTIONS"], {"sslmode": "prefer"})
        self.assertEqual(parse_database_url(""), {})

        with self.assertRaises(ValueError):
            parse_database_url("sqlite:///db.sqlite3")

    def test_production_checks_pass_with_complete_configuration(self):
        config = {
            "DEBUG": False,
            "PRODUCTION_CHECKS_ENABLED": True,
            "ALLOWED_HOSTS": ["snapgram.onrender.com"],
            "CSRF_TRUSTED_ORIGINS": ["https://snapgram.onrender.com"],
            "SECRET_KEY": "a" * 60,
            "STORAGES": {
                "default": {"BACKEND": "storages.backends.s3.S3Storage"},
                "staticfiles": {
                    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
                },
            },
            "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": False,
            "SECURE_HSTS_PRELOAD": False,
        }
        with override_settings(**config):
            self.assertEqual(check_production_configuration(None), [])

    def test_production_checks_flag_insecure_configuration(self):
        config = {
            "DEBUG": False,
            "PRODUCTION_CHECKS_ENABLED": True,
            "ALLOWED_HOSTS": [],
            "CSRF_TRUSTED_ORIGINS": [],
            "SECRET_KEY": "replace-with-a-long-random-secret-generated-locally",
            "STORAGES": {
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
            "EMAIL_BACKEND": "django.core.mail.backends.console.EmailBackend",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": True,
            "SECURE_HSTS_PRELOAD": True,
        }
        with override_settings(**config):
            results = check_production_configuration(None)
        self.assertEqual(
            {item.id for item in results},
            {
                "snapgram.E001",
                "snapgram.E002",
                "snapgram.E004",
                "snapgram.E005",
                "snapgram.E006",
                "snapgram.W001",
            },
        )

    def test_production_checks_reject_non_https_csrf_origin_and_wildcard_host(self):
        config = {
            "DEBUG": False,
            "PRODUCTION_CHECKS_ENABLED": True,
            "ALLOWED_HOSTS": ["*"],
            "CSRF_TRUSTED_ORIGINS": ["http://insecure.example.com"],
            "SECRET_KEY": "a" * 60,
            "STORAGES": {"default": {"BACKEND": "storages.backends.s3.S3Storage"}},
            "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS": False,
            "SECURE_HSTS_PRELOAD": False,
        }
        with override_settings(**config):
            results = check_production_configuration(None)
        self.assertEqual({item.id for item in results}, {"snapgram.E001", "snapgram.E003"})

    def test_production_checks_are_skipped_in_debug_or_dev_settings(self):
        with override_settings(
            DEBUG=True, PRODUCTION_CHECKS_ENABLED=True, ALLOWED_HOSTS=[]
        ):
            self.assertEqual(check_production_configuration(None), [])
        with override_settings(DEBUG=False, PRODUCTION_CHECKS_ENABLED=False):
            self.assertEqual(check_production_configuration(None), [])

    def test_admin_url_is_opt_in_outside_development(self):
        with override_settings(ENABLE_DJANGO_ADMIN=False):
            self.assertEqual(admin_urlpatterns(), [])
        with override_settings(ENABLE_DJANGO_ADMIN=True):
            patterns = admin_urlpatterns()
            self.assertEqual(len(patterns), 1)
            self.assertEqual(str(patterns[0].pattern), "django-admin/")


class Phase7SecurityCoverageTests(FeedTestCase):
    """Phase 7: CSRF, HTTP method, DB constraint, discovery, and header checks."""

    def test_csrf_required_on_every_state_changing_view(self):
        post = self.make_post(self.alice, "CSRF post")
        comment = Comment.objects.create(
            post=post, author=self.alice, text="Original comment"
        )
        notification = Notification.objects.create(
            recipient=self.alice,
            actor=self.bob,
            notification_type=Notification.Type.FOLLOW,
        )

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        urls = [
            reverse("accounts:profile_edit"),
            reverse("posts:create"),
            reverse("posts:edit", args=[post.pk]),
            reverse("posts:delete", args=[post.pk]),
            reverse("posts:toggle_like", args=[post.pk]),
            reverse("posts:add_comment", args=[post.pk]),
            reverse(
                "posts:comment_edit", args=[post.pk, comment.pk]
            ),
            reverse(
                "posts:comment_delete", args=[post.pk, comment.pk]
            ),
            reverse("social:toggle_follow", args=["bob"]),
            reverse("notifications:mark_read", args=[notification.pk]),
            reverse("notifications:mark_all_read"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(csrf_client.post(url).status_code, 403)

        anon_csrf = Client(enforce_csrf_checks=True)
        for url in [
            reverse("accounts:register"),
            reverse("accounts:login"),
            reverse("accounts:password_reset"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(anon_csrf.post(url).status_code, 403)

    def test_get_never_mutates_state(self):
        post = self.make_post(self.alice, "Method post")
        comment = Comment.objects.create(
            post=post, author=self.alice, text="Original comment"
        )
        self.client.force_login(self.bob)
        protected_gets = [
            reverse("social:toggle_follow", args=["alice"]),
            reverse("posts:toggle_like", args=[post.pk]),
            reverse("posts:add_comment", args=[post.pk]),
            reverse("posts:comment_edit", args=[post.pk, comment.pk]),
            reverse("posts:comment_delete", args=[post.pk, comment.pk]),
        ]
        for url in protected_gets:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)

        # Edit/delete GET renders a form only for the owner; neither mutates state.
        owner_client = Client()
        owner_client.force_login(self.alice)
        for name in ("posts:edit", "posts:delete"):
            url = reverse(name, args=[post.pk])
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(owner_client.get(url).status_code, 200)

        self.assertFalse(Follow.objects.exists())
        self.assertFalse(PostLike.objects.exists())
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())
        self.assertEqual(Comment.objects.get(pk=comment.pk).text, "Original comment")

    def test_database_constraints_reject_duplicates_and_self_relations(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Follow.objects.create(follower=self.alice, following=self.alice)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Follow.objects.create(follower=self.alice, following=self.bob)
            Follow.objects.create(follower=self.alice, following=self.bob)
        post = self.make_post(self.alice, "Constraint post")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PostLike.objects.create(user=self.bob, post=post)
            PostLike.objects.create(user=self.bob, post=post)

    def test_follow_service_is_idempotent(self):
        follow_user(self.alice, self.bob)
        follow_user(self.alice, self.bob)
        self.assertEqual(
            Follow.objects.filter(follower=self.alice, following=self.bob).count(), 1
        )

    def test_discovery_edge_cases_and_escaping(self):
        self.alice.profile.display_name = "<script>alert('xss')</script>"
        self.alice.profile.save()
        self.alice.profile.avatar = image_upload("alice-avatar.png")
        self.alice.profile.save()

        response = self.client.get(
            reverse("social:user_search"), {"q": "<script>alert('xss')</script>"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<script>alert('xss')</script>")
        self.assertContains(response, "&lt;script&gt;")
        self.assertContains(response, self.alice.profile.avatar.url)

        long_query = "a" * 500
        long_response = self.client.get(
            reverse("social:user_search"), {"q": long_query, "page": "bad"}
        )
        self.assertEqual(long_response.status_code, 200)
        self.assertEqual(long_response.context["page_obj"].number, 1)

        for query in ["'", "%", "_", "alice OR 1=1", "a" * 5000]:
            with self.subTest(query=query[:40]):
                self.assertEqual(
                    self.client.get(
                        reverse("social:user_search"), {"q": query}
                    ).status_code,
                    200,
                )

    def test_protocol_relative_next_redirect_is_ignored(self):
        follow_user(self.bob, self.alice)
        notification = Notification.objects.get()
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("notifications:mark_read", args=[notification.pk]),
            {"next": "//evil.example.com/"},
        )
        self.assertRedirects(response, reverse("notifications:list"))

    def test_production_security_headers_present(self):
        with override_settings(
            SECURE_SSL_REDIRECT=False,
            SECURE_HSTS_SECONDS=0,
            SECURE_CONTENT_TYPE_NOSNIFF=True,
            SECURE_REFERRER_POLICY="same-origin",
            X_FRAME_OPTIONS="DENY",
        ):
            self.client.force_login(self.alice)
            response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertEqual(response["X-Frame-Options"], "DENY")

    def test_password_reset_email_uses_https_when_request_is_secure(self):
        with override_settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            SECURE_SSL_REDIRECT=True,
        ):
            response = self.client.post(
                reverse("accounts:password_reset"),
                {"email": self.alice.email},
                secure=True,
            )
            self.assertRedirects(
                response,
                reverse("accounts:password_reset_done"),
                fetch_redirect_response=False,
            )
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn("https://", mail.outbox[0].body)

            # Invalid token shows the invalid-link page instead of resetting.
            confirm = self.client.get(
                reverse(
                    "accounts:password_reset_confirm",
                    args=["invalid-uid", "invalid-token"],
                ),
                secure=True,
            )
            self.assertContains(confirm, "invalid", status_code=200)


class AppShellLayoutTests(FeedTestCase):
    def test_left_sidebar_and_bottom_nav_present_on_home(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'class="app-sidebar"')
        self.assertContains(response, 'class="mobile-bottom-nav"')
        self.assertContains(response, "Discover")
        self.assertContains(response, 'aria-label="Home"')

    def test_right_sidebar_shows_real_suggestions_and_excludes_self(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Suggested for you")
        self.assertContains(response, reverse("accounts:profile_detail", args=["bob"]))
        self.assertEqual(
            [u.pk for u in response.context["suggested_users"]], [self.bob.pk]
        )

        follow_user(self.alice, self.bob)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(list(response.context["suggested_users"]), [])

    def test_anonymous_home_redirects_to_landing(self):
        response = self.client.get(reverse("core:home"))
        self.assertRedirects(
            response,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )
        landing = self.client.get(reverse("core:home"), follow=True)
        self.assertTemplateUsed(landing, "core/landing.html")
        self.assertContains(landing, "Your moments.")

    def test_stories_strip_has_no_placeholder_content(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.context["story_authors"], [])
        self.assertNotContains(response, 'class="stories-strip"')


class LandingPageTests(TestCase):
    """Public landing page route, content and redirects."""

    def test_landing_route_is_separate_and_renders_for_anonymous_visitors(self):
        self.assertEqual(reverse("core:landing"), "/welcome/")
        self.assertNotEqual(reverse("core:landing"), reverse("core:home"))
        response = self.client.get(reverse("core:landing"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/landing.html")
        self.assertContains(response, 'class="page-landing"')

    def test_landing_renders_all_required_sections(self):
        response = self.client.get(reverse("core:landing"))
        self.assertContains(response, "Your moments.")
        self.assertContains(response, "Your people.")
        self.assertContains(response, "Your world.")
        self.assertContains(response, 'id="preview"')
        self.assertContains(response, 'id="features"')
        self.assertContains(response, 'id="about"')
        self.assertContains(response, "How SNAPGRAM works")
        for step in ("Join", "Connect", "Share"):
            self.assertContains(response, f"<h3>{step}</h3>")
        self.assertContains(response, "Your world is waiting.")
        self.assertContains(response, "landing-footer")
        self.assertContains(response, 'href="#features"', count=3)
        self.assertContains(response, 'href="#about"', count=3)

    def test_landing_lists_only_the_eight_implemented_features(self):
        response = self.client.get(reverse("core:landing"))
        feature_areas = (
            "Photo sharing",
            "Feed",
            "Profiles",
            "Following",
            "Likes",
            "Comments",
            "Notifications",
            "Discovery",
        )
        for area in feature_areas:
            self.assertContains(response, f"<h3>{area}</h3>", count=1)
        self.assertContains(response, "landing-feature-grid")
        self.assertContains(response, "landing-feature ", count=8)

    def test_landing_navigation_and_ctas_use_existing_auth_routes(self):
        response = self.client.get(reverse("core:landing"))
        login_url = reverse("accounts:login")
        register_url = reverse("accounts:register")
        self.assertContains(response, f'href="{login_url}"')
        self.assertContains(response, f'href="{register_url}"')
        self.assertGreaterEqual(response.content.decode().count(f'href="{login_url}"'), 4)
        self.assertGreaterEqual(response.content.decode().count(f'href="{register_url}"'), 4)

    def test_landing_reuses_local_brand_assets(self):
        response = self.client.get(reverse("core:landing"))
        self.assertContains(response, "img/auth-login.webp")
        self.assertContains(response, "img/auth-register.webp")
        self.assertContains(response, "js/landing.js")
        self.assertNotContains(response, 'src="http')
        self.assertNotContains(response, 'href="http')

    def test_interface_preview_is_static_and_has_no_fake_controls(self):
        response = self.client.get(reverse("core:landing"))
        content = response.content.decode()
        self.assertIn('class="landing-preview-figure"', content)
        preview = content.split('class="landing-preview-figure"', 1)[1].split("</figure>", 1)[0]
        self.assertIn('role="img"', preview)
        self.assertIn('aria-hidden="true"', preview)
        for interactive in ("<a ", "<button", "<form", "<input", "<select", "<textarea"):
            self.assertNotIn(interactive, preview)
        self.assertIn("Latest photos", preview)
        self.assertIn("Suggested for you", preview)

    def test_authenticated_visitor_is_redirected_from_landing_to_feed(self):
        user = User.objects.create_user(
            username="landinguser",
            email="landing@example.com",
            password=PASSWORD,
        )
        self.client.force_login(user)
        response = self.client.get(reverse("core:landing"))
        self.assertRedirects(
            response,
            reverse("core:home"),
            fetch_redirect_response=False,
        )
        followed = self.client.get(reverse("core:landing"), follow=True)
        self.assertContains(followed, "Latest photos")
        self.assertNotContains(followed, "Your moments.")

    def test_root_sends_anonymous_visitors_to_landing_and_shows_feed_when_signed_in(self):
        anonymous = self.client.get(reverse("core:home"))
        self.assertRedirects(
            anonymous,
            reverse("core:landing"),
            fetch_redirect_response=False,
        )
        followed = self.client.get(reverse("core:home"), follow=True)
        self.assertTemplateUsed(followed, "core/landing.html")
        self.assertContains(followed, "Your moments.")

        user = User.objects.create_user(
            username="feeduser",
            email="feed@example.com",
            password=PASSWORD,
        )
        self.client.force_login(user)
        authenticated = self.client.get(reverse("core:home"))
        self.assertEqual(authenticated.status_code, 200)
        self.assertTemplateUsed(authenticated, "core/home.html")
        self.assertContains(authenticated, "Latest photos")
        self.assertNotContains(authenticated, "Your moments.")
