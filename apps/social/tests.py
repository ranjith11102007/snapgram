"""Phase 4 tests: follow/unfollow, followers/following lists."""

import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.social.models import Follow
from apps.social.services import (
    follower_count,
    following_count,
    is_following,
)

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


class FollowTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_social_media_")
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


class FollowToggleTests(FollowTestCase):
    def test_follow_requires_login(self):
        response = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
        )
        self.assertEqual(response.status_code, 302)

    def test_follow_success(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
        )
        self.assertRedirects(response, reverse("accounts:profile_detail", args=["bob"]))
        self.assertTrue(
            Follow.objects.filter(follower=self.alice, following=self.bob).exists()
        )
        self.assertEqual(follower_count(self.bob), 1)
        self.assertEqual(following_count(self.alice), 1)

    def test_unfollow_success(self):
        Follow.objects.create(follower=self.alice, following=self.bob)
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
        )
        self.assertRedirects(response, reverse("accounts:profile_detail", args=["bob"]))
        self.assertFalse(
            Follow.objects.filter(follower=self.alice, following=self.bob).exists()
        )
        self.assertEqual(follower_count(self.bob), 0)
        self.assertEqual(following_count(self.alice), 0)

    def test_duplicate_follow_prevented(self):
        # Test the full follow/unfollow cycle with UniqueConstraint.
        # First follow creates a follow record; second click unfollows.
        self.client.force_login(self.alice)
        # First follow
        response1 = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
        )
        self.assertRedirects(response1, reverse("accounts:profile_detail", args=["bob"]))
        self.assertEqual(follower_count(self.bob), 1)
        # Second click unfollows
        response2 = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
        )
        self.assertRedirects(response2, reverse("accounts:profile_detail", args=["bob"]))
        # Count should be 0 after unfollow
        self.assertEqual(follower_count(self.bob), 0)
        self.assertEqual(following_count(self.alice), 0)

    def test_self_follow_prevented(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("social:toggle_follow", args=["alice"]),
        )
        self.assertEqual(response.status_code, 403)
        # No self-follow record should exist for alice
        self.assertFalse(
            Follow.objects.filter(follower=self.alice, following=self.alice).exists()
        )

    def test_anonymous_follow_blocked(self):
        response = self.client.post(
            reverse("social:toggle_follow", args=["bob"]),
            {"action": "follow"},
        )
        self.assertEqual(response.status_code, 302)


class FollowerFollowingListsTests(FollowTestCase):
    def setUp(self):
        super().setUp()
        # Bob follows Alice (so bob is a follower of alice)
        Follow.objects.create(follower=self.bob, following=self.alice)

    def test_followers_list(self):
        self.client.force_login(self.bob)
        response = self.client.get(reverse("social:followers_list", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        # Followers list shows users who follow alice; bob is a follower
        self.assertContains(response, "bob")
        self.assertContains(response, "@bob")

    def test_followers_list_pagination(self):
        # Add more followers
        for i in range(15):
            User.objects.create_user(
                username=f"follower{i}",
                email=f"follower{i}@example.com",
                password=PASSWORD,
            )
            Follow.objects.create(follower=get_user_model().objects.get(username=f"follower{i}"), following=self.alice)

        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:followers_list", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["page_obj"].has_next())

    def test_following_list_empty_for_no_follows(self):
        # Create a user with no follows
        user = User.objects.create_user(
            username="lonely", email="lonely@example.com", password=PASSWORD
        )
        self.client.force_login(user)
        response = self.client.get(reverse("social:following_list", args=["lonely"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not following anyone")

    def test_followers_and_counts_on_profile(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_detail", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        # Profile shows follow counts; bob follows alice (1 follower), alice follows no one (0 following)
        self.assertContains(response, "1 followers")
        self.assertContains(response, "0 following")


class ProfileIntegrationTests(FollowTestCase):
    def test_profile_shows_follow_button_when_not_following(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_detail", args=["bob"]))
        self.assertContains(response, 'data-action="follow"')
        self.assertNotContains(response, 'data-action="unfollow"')

    def test_profile_hides_follow_button_when_own_profile(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_detail", args=["alice"]))
        self.assertNotContains(response, 'data-action="follow"')
        self.assertNotContains(response, 'data-action="unfollow"')

    def test_profile_shows_unfollow_button_when_following(self):
        Follow.objects.create(follower=self.alice, following=self.bob)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_detail", args=["bob"]))
        self.assertContains(response, 'data-action="unfollow"')
        self.assertNotContains(response, 'data-action="follow"')


class UserSearchTests(TestCase):
    """Phase 6: public user discovery."""

    def setUp(self):
        self.alice = User.objects.create_user(
            username="alice", email="alice@example.com", password=PASSWORD
        )
        self.alice.profile.display_name = "Alice Rivera"
        self.alice.profile.save()
        self.bob = User.objects.create_user(
            username="bob", email="bob@example.com", password=PASSWORD
        )
        self.bob.profile.display_name = "Bob Builder"
        self.bob.profile.save()

    def test_search_by_username_is_case_insensitive(self):
        response = self.client.get(reverse("social:user_search"), {"q": "ALI"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["results"]), [self.alice])
        self.assertContains(response, "@alice")
        self.assertContains(response, "Alice Rivera")
        self.assertContains(response, reverse("accounts:profile_detail", args=["alice"]))
        self.assertNotContains(response, "@bob")

    def test_search_by_display_name_is_case_insensitive(self):
        response = self.client.get(reverse("social:user_search"), {"q": "builder"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["results"]), [self.bob])
        self.assertContains(response, "Bob Builder")
        self.assertContains(response, "@bob")

    def test_search_shows_avatar_or_placeholder_and_profile_link(self):
        response = self.client.get(reverse("social:user_search"), {"q": "alice"})
        self.assertContains(response, "avatar--placeholder")
        self.assertContains(
            response, f'href="{reverse("accounts:profile_detail", args=["alice"])}"'
        )
        self.assertContains(response, "View profile")

    def test_search_pagination_preserves_query(self):
        for i in range(15):
            user = User.objects.create_user(
                username=f"finder{i}", email=f"finder{i}@example.com", password=PASSWORD
            )
            user.profile.display_name = "Findable Person"
            user.profile.save()

        page1 = self.client.get(reverse("social:user_search"), {"q": "find"})
        self.assertEqual(len(page1.context["results"]), 10)
        self.assertTrue(page1.context["page_obj"].has_next())
        self.assertContains(page1, "q=find&amp;page=2")

        page2 = self.client.get(reverse("social:user_search"), {"q": "find", "page": 2})
        self.assertEqual(page2.context["page_obj"].paginator.count, 15)
        self.assertEqual(len(page2.context["results"]), 5)

    def test_empty_states_for_blank_query_and_no_matches(self):
        blank = self.client.get(reverse("social:user_search"))
        self.assertEqual(blank.status_code, 200)
        self.assertContains(blank, "Who would you like to find?")

        missing = self.client.get(reverse("social:user_search"), {"q": "nobody_here"})
        self.assertEqual(missing.status_code, 200)
        self.assertContains(missing, "No users found")
        self.assertEqual(len(missing.context["results"]), 0)

    def test_search_query_count_is_flat_as_users_grow(self):
        def count_queries(total):
            User.objects.filter(username__startswith="perf").delete()
            for i in range(total):
                user = User.objects.create_user(
                    username=f"perf{i}",
                    email=f"perf{i}@example.com",
                    password=PASSWORD,
                )
                user.profile.display_name = "Perf Person"
                user.profile.save()
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(reverse("social:user_search"), {"q": "perf"})
            return len(ctx.captured_queries)

        self.assertEqual(count_queries(2), count_queries(15))

    def test_search_creates_no_users(self):
        count_before = User.objects.count()
        self.client.get(reverse("social:user_search"), {"q": "ghost"})
        self.assertEqual(User.objects.count(), count_before)



class ProfileCardAndFollowJsonTests(FollowTestCase):
    def make_post(self, author, caption):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        from apps.posts.models import Post

        buffer = io.BytesIO()
        Image.new("RGB", (60, 60), (90, 120, 180)).save(buffer, format="PNG")
        return Post.objects.create(
            author=author,
            caption=caption,
            image=SimpleUploadedFile(
                f"{caption}.png", buffer.getvalue(), content_type="image/png"
            ),
        )

    def test_profile_card_is_public_and_shows_real_profile_data(self):
        self.alice.profile.display_name = "Alice Rivera"
        self.alice.profile.bio = "Sharing weekend light."
        self.alice.profile.save()
        post = self.make_post(self.alice, "Card photo")

        response = self.client.get(reverse("social:profile_card", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "@alice")
        self.assertContains(response, "Alice Rivera")
        self.assertContains(response, "Sharing weekend light.")
        self.assertContains(response, post.get_absolute_url())
        self.assertContains(response, post.image.url)
        self.assertContains(response, "View profile")
        self.assertContains(response, "Log in to follow")
        self.assertNotContains(response, "Edit profile")
        self.assertNotContains(response, "data-hover-follow")

        missing = self.client.get(reverse("social:profile_card", args=["nobody"]))
        self.assertEqual(missing.status_code, 404)

    def test_profile_card_actions_reflect_viewer_and_follow_state(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_card", args=["bob"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-action="follow"')
        self.assertContains(response, ">Follow</button>")
        self.assertContains(response, reverse("chat:start"))
        self.assertContains(response, 'name="username" value="bob"')
        self.assertContains(
            response, reverse("social:toggle_follow", args=["bob"])
        )

        Follow.objects.create(follower=self.alice, following=self.bob)
        response = self.client.get(reverse("social:profile_card", args=["bob"]))
        self.assertContains(response, 'data-action="unfollow"')
        self.assertContains(response, ">Unfollow</button>")

        own_card = self.client.get(reverse("social:profile_card", args=["alice"]))
        self.assertContains(own_card, "Edit profile")
        self.assertNotContains(own_card, "data-hover-follow")

    def test_toggle_follow_json_response_for_ajax_and_json_requests(self):
        self.client.force_login(self.alice)
        url = reverse("social:toggle_follow", args=["bob"])

        response = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["type"], "follow")
        self.assertTrue(response.json()["following"])
        self.assertEqual(response.json()["followers_count"], 1)
        self.assertEqual(response.json()["following_count"], 1)

        response = self.client.post(
            url,
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["type"], "unfollow")
        self.assertFalse(response.json()["following"])
        self.assertEqual(response.json()["followers_count"], 0)

        self_response = self.client.post(
            reverse("social:toggle_follow", args=["alice"]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(self_response.status_code, 403)
        self.assertEqual(
            self_response.json()["detail"], "You cannot follow yourself."
        )

    def test_profile_page_includes_follow_hooks_without_inline_script(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("social:profile_detail", args=["bob"]))
        self.assertContains(response, 'class="btn btn--sm follow-button"')
        self.assertContains(response, "data-followers-stat")
        self.assertNotContains(response, "fetch('/u/'")
