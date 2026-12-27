"""Phase 1 tests: registration, authentication, profiles, avatars, password reset."""

import io
import os
import re
import shutil
import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.posts.models import Post, SavedPost

from .models import Profile

User = get_user_model()
PASSWORD = "Str0ng!Pass2026"


def make_image_bytes(fmt="PNG", size=(120, 120), color=(40, 80, 160)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def make_avatar_upload(name="avatar.png", fmt="PNG", size=(120, 120), content=None):
    data = content if content is not None else make_image_bytes(fmt, size)
    return SimpleUploadedFile(name, data, content_type=f"image/{fmt.lower()}")


class RegistrationTests(TestCase):
    def post_registration(self, **overrides):
        data = {
            "full_name": "Alice Rivera",
            "username": "alice",
            "email": "Alice@Example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return self.client.post(reverse("accounts:register"), data)

    def test_registration_success_creates_profile_and_logs_in(self):
        response = self.post_registration()
        self.assertRedirects(response, "/", fetch_redirect_response=False)

        user = User.objects.get(username="alice")
        self.assertEqual(user.email, "alice@example.com")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.password.startswith("pbkdf2_"))
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertEqual(user.profile.display_name, "Alice Rivera")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any("Welcome to SNAPGRAM" in str(m) for m in messages))

    def test_registration_requires_all_fields(self):
        response = self.client.post(reverse("accounts:register"), {})
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        for field in ("full_name", "username", "email", "password1", "password2"):
            self.assertIn(field, form.errors)
        self.assertEqual(User.objects.count(), 0)

    def test_registration_normalises_full_name_and_stores_it_in_profile(self):
        self.post_registration(full_name="  Alice   Rivera  ")
        user = User.objects.get(username="alice")
        self.assertEqual(user.profile.display_name, "Alice Rivera")

    def test_registration_rejects_password_mismatch(self):
        response = self.post_registration(password2="Different!Pass2026")
        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_registration_rejects_weak_password(self):
        response = self.post_registration(password1="123", password2="123")
        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_registration_rejects_duplicate_username_case_insensitive(self):
        User.objects.create_user(username="Alice", email="a@example.com", password=PASSWORD)
        response = self.post_registration(email="other@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_registration_rejects_duplicate_email_case_insensitive(self):
        User.objects.create_user(username="bob", email="alice@example.com", password=PASSWORD)
        response = self.post_registration()
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_authenticated_user_is_redirected_from_register(self):
        User.objects.create_user(username="bob", email="bob@example.com", password=PASSWORD)
        self.client.login(username="bob", password=PASSWORD)
        response = self.client.get(reverse("accounts:register"))
        self.assertRedirects(response, "/", fetch_redirect_response=False)


class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="bob", email="bob@example.com", password=PASSWORD
        )

    def test_login_success(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_failure_wrong_password(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": "Wrong!Pass2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_failure_unknown_user(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "nobody", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_email_is_case_insensitive(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "BOB@Example.com", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_with_email_wrong_password_uses_generic_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob@example.com", "password": "Wrong!Pass2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Please enter a correct email or username and password.",
            response.context["form"].non_field_errors()[0],
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_remember_me_uses_standard_session_age(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": PASSWORD, "remember_me": "on"},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        session = self.client.session
        self.assertFalse(session.get_expire_at_browser_close())
        self.assertGreater(
            session.get_expiry_age(), settings.SESSION_COOKIE_AGE - 60
        )

    def test_login_without_remember_me_expires_when_browser_closes(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        session = self.client.session
        self.assertTrue(session.get_expire_at_browser_close())

    def test_login_safe_next_redirect(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": PASSWORD, "next": "/profile/edit/"},
        )
        self.assertRedirects(response, "/profile/edit/")

    def test_login_rejects_external_next_redirect(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "bob", "password": PASSWORD, "next": "https://evil.example/"},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)

    def test_logout_clears_session(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        response = csrf_client.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 403)
        self.assertIn("_auth_user_id", csrf_client.session)


class ProfileTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="snapgram_test_media_")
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

    def test_profile_automatically_created_for_each_user(self):
        self.assertTrue(Profile.objects.filter(user=self.alice).exists())
        self.assertTrue(Profile.objects.filter(user=self.bob).exists())

    def test_public_profile_is_viewable_while_anonymous(self):
        profile = self.alice.profile
        profile.display_name = "Alice Rivera"
        profile.bio = "Photography and coffee."
        profile.location = "Chennai"
        profile.website = "https://example.com"
        profile.save()

        response = self.client.get(reverse("accounts:profile_detail", args=["alice"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alice Rivera")
        self.assertContains(response, "@alice")
        self.assertContains(response, "Photography and coffee.")
        self.assertContains(response, "Chennai")
        self.assertContains(response, "https://example.com")
        self.assertContains(response, self.alice.date_joined.strftime("%B"))
        self.assertNotContains(response, "Edit profile")

    def test_profile_shows_initials_without_avatar(self):
        profile = self.alice.profile
        profile.display_name = "Alice Rivera"
        profile.save()
        response = self.client.get(reverse("accounts:profile_detail", args=["alice"]))
        self.assertContains(response, "AR")

    def test_profile_detail_returns_404_for_unknown_user(self):
        response = self.client.get(reverse("accounts:profile_detail", args=["unknown"]))
        self.assertEqual(response.status_code, 404)

    def test_profile_edit_requires_login(self):
        response = self.client.get(reverse("accounts:profile_edit"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={reverse('accounts:profile_edit')}"
        )

    def test_profile_edit_updates_own_profile(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "Alice R.",
                "bio": "Hello SNAPGRAM!",
                "website": "https://example.org",
                "location": "Bengaluru",
            },
        )
        self.assertRedirects(
            response, reverse("accounts:profile_detail", args=["alice"])
        )
        self.alice.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.display_name, "Alice R.")
        self.assertEqual(self.alice.profile.bio, "Hello SNAPGRAM!")
        self.assertEqual(self.alice.profile.website, "https://example.org")
        self.assertEqual(self.alice.profile.location, "Bengaluru")

    def test_profile_edit_cannot_modify_another_users_profile(self):
        self.client.force_login(self.bob)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "user": self.alice.pk,
                "display_name": "Bob's name",
                "bio": "Bob's bio",
                "website": "",
                "location": "",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile_detail", args=["bob"]))
        self.alice.profile.refresh_from_db()
        self.bob.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.display_name, "")
        self.assertEqual(self.alice.profile.bio, "")
        self.assertEqual(self.bob.profile.user_id, self.bob.pk)
        self.assertEqual(self.bob.profile.display_name, "Bob's name")

    def test_profile_edit_accepts_valid_avatar_and_processes_it(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "",
                "bio": "",
                "website": "",
                "location": "",
                "avatar": make_avatar_upload("my photo.PNG", "PNG", (800, 400)),
            },
        )
        self.assertRedirects(
            response, reverse("accounts:profile_detail", args=["alice"])
        )
        self.alice.profile.refresh_from_db()
        self.assertTrue(self.alice.profile.avatar.name.startswith("avatars/"))
        self.assertTrue(self.alice.profile.avatar.name.endswith(".webp"))
        self.assertNotIn("my photo", self.alice.profile.avatar.name)

        with Image.open(self.alice.profile.avatar.path) as stored:
            self.assertEqual(stored.format, "WEBP")
            self.assertEqual(stored.size, (512, 512))
            self.assertEqual(stored.info.get("exif"), None)

        detail = self.client.get(reverse("accounts:profile_detail", args=["alice"]))
        self.assertContains(detail, self.alice.profile.avatar.url)

    def test_replacing_avatar_deletes_previous_file(self):
        self.client.force_login(self.alice)
        data = {"display_name": "", "bio": "", "website": "", "location": ""}
        self.client.post(
            reverse("accounts:profile_edit"),
            {**data, "avatar": make_avatar_upload("first.png")},
        )
        self.alice.profile.refresh_from_db()
        first_path = self.alice.profile.avatar.path

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("accounts:profile_edit"),
                {**data, "avatar": make_avatar_upload("second.png", "JPEG")},
            )
        self.alice.profile.refresh_from_db()
        self.assertFalse(os.path.exists(first_path))
        self.assertTrue(os.path.exists(self.alice.profile.avatar.path))

    def test_clearing_avatar_removes_file(self):
        self.client.force_login(self.alice)
        data = {"display_name": "", "bio": "", "website": "", "location": ""}
        self.client.post(
            reverse("accounts:profile_edit"),
            {**data, "avatar": make_avatar_upload("first.png")},
        )
        self.alice.profile.refresh_from_db()
        first_path = self.alice.profile.avatar.path

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("accounts:profile_edit"), {**data, "avatar-clear": "on"}
            )
        self.alice.profile.refresh_from_db()
        self.assertFalse(self.alice.profile.avatar)
        self.assertFalse(os.path.exists(first_path))

    def test_avatar_rejects_unsupported_format(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "",
                "bio": "",
                "website": "",
                "location": "",
                "avatar": make_avatar_upload("animation.gif", "GIF"),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("avatar", response.context["form"].errors)
        self.assertFalse(self.alice.profile.avatar)

    def test_avatar_rejects_corrupt_file_with_image_extension(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "",
                "bio": "",
                "website": "",
                "location": "",
                "avatar": make_avatar_upload(
                    "fake.png", content=b"<svg onload='alert(1)'></svg>"
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("avatar", response.context["form"].errors)
        self.assertFalse(self.alice.profile.avatar)

    def test_avatar_rejects_file_over_five_megabytes(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "",
                "bio": "",
                "website": "",
                "location": "",
                "avatar": make_avatar_upload(
                    "huge.png", content=b"x" * (5 * 1024 * 1024 + 1)
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("5 MB", str(response.context["form"].errors["avatar"]))
        self.assertFalse(self.alice.profile.avatar)

    def test_avatar_rejects_excessive_dimensions(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "",
                "bio": "",
                "website": "",
                "location": "",
                "avatar": make_avatar_upload("wide.png", "PNG", (6001, 100)),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("dimensions", str(response.context["form"].errors["avatar"]))
        self.assertFalse(self.alice.profile.avatar)

    def test_user_content_is_escaped_in_profile_template(self):
        profile = self.alice.profile
        profile.bio = "<script>alert('xss')</script>"
        profile.display_name = "<b>Alice</b>"
        profile.save()
        response = self.client.get(reverse("accounts:profile_detail", args=["alice"]))
        self.assertContains(response, "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert('xss')</script>")
        self.assertNotContains(response, "<b>Alice</b>")


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="carol", email="carol@example.com", password=PASSWORD
        )

    def test_password_reset_flow(self):
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": "carol@example.com"}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"http://testserver\S*/accounts/password-reset/\S+/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_response = self.client.get(match.group(0), follow=True)
        self.assertEqual(confirm_response.status_code, 200)

        new_password = "N3w!SecurePassword2026"
        reset_response = self.client.post(
            confirm_response.request["PATH_INFO"],
            {"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(reset_response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))


class AuthPageShellTests(TestCase):
    """The bright auth design keeps the shared shell and existing auth flows."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="carol", email="carol@example.com", password=PASSWORD
        )

    def assert_shared_auth_shell(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Share Moments. Connect People.")
        self.assertContains(
            response,
            f'class="auth-home-link" href="{reverse("core:landing")}"',
            count=1,
        )
        self.assertContains(response, "data-auth-home", count=1)
        self.assertContains(response, "js/auth.js")
        self.assertNotContains(response, "Google")
        self.assertNotContains(response, "accounts.google")

    def test_login_page_uses_shared_auth_shell(self):
        response = self.client.get(reverse("accounts:login"))
        self.assert_shared_auth_shell(response)
        self.assertContains(response, "auth-login.webp")
        self.assertContains(response, "Email or username")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'name="remember_me"')
        self.assertContains(response, "Forgot password?")
        self.assertContains(response, 'action="/accounts/login/"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "data-password-toggle", count=1)
        self.assertContains(response, 'aria-controls="id_password"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, f'href="{reverse("accounts:register")}"')

    def test_register_page_uses_shared_auth_shell(self):
        response = self.client.get(reverse("accounts:register"))
        self.assert_shared_auth_shell(response)
        self.assertContains(response, "auth-register.webp")
        for field in ("full_name", "username", "email", "password1", "password2"):
            self.assertContains(response, f'name="{field}"')
        for label in (
            "Full Name",
            "Username",
            "Email Address",
            "Password",
            "Confirm Password",
        ):
            self.assertContains(response, f">{label}</label>")
        self.assertContains(response, 'action="/accounts/register/"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "data-password-toggle", count=2)
        self.assertContains(response, 'aria-controls="id_password1"')
        self.assertContains(response, 'aria-controls="id_password2"')
        self.assertContains(response, 'autocomplete="name"')
        self.assertContains(response, f'href="{reverse("accounts:login")}"')

    def test_password_reset_request_page_uses_shared_auth_shell(self):
        response = self.client.get(reverse("accounts:password_reset"))
        self.assert_shared_auth_shell(response)
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'action="/accounts/password-reset/"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, f'href="{reverse("accounts:login")}"')

    def test_password_reset_done_page_uses_shared_auth_shell(self):
        response = self.client.get(reverse("accounts:password_reset_done"))
        self.assert_shared_auth_shell(response)
        self.assertContains(response, f'href="{reverse("accounts:login")}"')

    def test_password_reset_confirm_and_complete_pages_use_shared_auth_shell(self):
        self.client.post(
            reverse("accounts:password_reset"), {"email": "carol@example.com"}
        )
        link = re.search(
            r"http://testserver\S*/accounts/password-reset/\S+/", mail.outbox[0].body
        ).group(0)
        confirm_response = self.client.get(link, follow=True)
        self.assert_shared_auth_shell(confirm_response)
        self.assertContains(confirm_response, 'name="new_password1"')
        self.assertContains(confirm_response, 'name="new_password2"')
        self.assertContains(confirm_response, "csrfmiddlewaretoken")
        self.assertContains(confirm_response, "data-password-toggle", count=2)

        new_password = "N3w!SecurePassword2026"
        reset_response = self.client.post(
            confirm_response.request["PATH_INFO"],
            {"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(reset_response, reverse("accounts:password_reset_complete"))
        complete_response = self.client.get(reverse("accounts:password_reset_complete"))
        self.assert_shared_auth_shell(complete_response)
        self.assertContains(complete_response, f'href="{reverse("accounts:login")}"')
        self.assertContains(complete_response, "Password")

    def test_invalid_password_reset_link_uses_shared_auth_shell(self):
        response = self.client.get(
            reverse(
                "accounts:password_reset_confirm",
                kwargs={"uidb64": "MQ", "token": "bad-token"},
            )
        )
        self.assert_shared_auth_shell(response)
        self.assertContains(response, "invalid")
        self.assertContains(response, f'href="{reverse("accounts:password_reset")}"')

    def test_password_reset_pages_keep_their_post_targets(self):
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": "carol@example.com"}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))

    def test_auth_forms_require_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        cases = [
            ("accounts:login", {"username": "carol", "password": PASSWORD}),
            (
                "accounts:register",
                {
                    "full_name": "New User",
                    "username": "newuser",
                    "email": "newuser@example.com",
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                },
            ),
            ("accounts:password_reset", {"email": "carol@example.com"}),
        ]
        for url_name, payload in cases:
            response = csrf_client.post(reverse(url_name), payload)
            self.assertEqual(response.status_code, 403, url_name)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 0)


class SettingsAndPasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="alice", email="alice@example.com", password=PASSWORD
        )

    def test_settings_requires_login(self):
        response = self.client.get(reverse("accounts:settings"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:settings')}",
        )

    def test_settings_shows_working_sections_and_counts(self):
        post = Post.objects.create(
            author=self.user,
            caption="Saved setting photo",
            image=make_avatar_upload("setting-photo.png"),
        )
        SavedPost.objects.create(user=self.user, post=post)
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:settings"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/settings.html")
        self.assertContains(response, "Settings")
        self.assertContains(response, "Edit profile")
        self.assertContains(response, "Saved posts")
        self.assertContains(response, "1 saved photo")
        self.assertContains(response, "Appearance")
        self.assertContains(response, 'data-theme-choice="system"')
        self.assertContains(response, 'data-theme-choice="light"')
        self.assertContains(response, 'data-theme-choice="dark"')
        self.assertContains(response, "Change password")
        self.assertContains(response, "Log out")
        self.assertContains(response, reverse("accounts:profile_edit"))
        self.assertContains(response, reverse("accounts:saved_posts"))
        self.assertContains(response, reverse("accounts:password_change"))

    def test_edit_profile_page_uses_grouped_preview_layout(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:profile_edit"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/profile_edit.html")
        self.assertContains(response, "Edit profile")
        self.assertContains(response, "Profile photo")
        self.assertContains(response, "About you")
        self.assertContains(response, "Save changes")
        self.assertContains(response, "edit-profile-preview")
        self.assertContains(response, reverse("accounts:settings"))

    def test_password_change_requires_login(self):
        response = self.client.get(reverse("accounts:password_change"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:password_change')}",
        )

    def test_password_change_form_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/password_change.html")
        self.assertContains(response, "Change password")
        self.assertContains(response, 'name="old_password"')
        self.assertContains(response, 'name="new_password1"')
        self.assertContains(response, 'name="new_password2"')

    def test_password_change_rejects_wrong_current_password(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": "Wrong!Pass2026",
                "new_password1": "N3w!SecurePass2026",
                "new_password2": "N3w!SecurePass2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_change_updates_password_and_redirects_to_settings(self):
        self.client.force_login(self.user)
        new_password = "N3w!SecurePass2026"
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(
            response, reverse("accounts:settings"), fetch_redirect_response=False
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertFalse(self.user.check_password(PASSWORD))
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(
            any("password has been updated" in str(message) for message in messages)
        )
        self.assertEqual(
            self.client.get(reverse("accounts:settings")).status_code, 200
        )
