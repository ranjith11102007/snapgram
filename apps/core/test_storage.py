"""Tests for Supabase-aware S3 public URL generation."""

from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from config.storage import (
    S3_STORAGE_BACKEND,
    SUPABASE_STORAGE_BACKEND,
    SupabaseS3Storage,
    resolve_storage_backend,
)


class StorageBackendResolutionTests(SimpleTestCase):
    def test_plain_s3_storage_uses_supabase_aware_backend(self):
        self.assertEqual(
            resolve_storage_backend(S3_STORAGE_BACKEND),
            SUPABASE_STORAGE_BACKEND,
        )

    def test_other_backends_are_left_unchanged(self):
        filesystem = "django.core.files.storage.FileSystemStorage"
        self.assertEqual(resolve_storage_backend(filesystem), filesystem)
        self.assertEqual(
            resolve_storage_backend(SUPABASE_STORAGE_BACKEND),
            SUPABASE_STORAGE_BACKEND,
        )


class SupabaseS3StorageTests(SimpleTestCase):
    BASE_SETTINGS = {
        "AWS_ACCESS_KEY_ID": "test-access-key",
        "AWS_SECRET_ACCESS_KEY": "test-secret-key",
        "AWS_STORAGE_BUCKET_NAME": "snapgram-media",
        "AWS_S3_ENDPOINT_URL": "https://project-ref.supabase.co/storage/v1/s3",
        "AWS_S3_REGION_NAME": "us-east-1",
        "AWS_S3_ADDRESSING_STYLE": "path",
        "AWS_QUERYSTRING_AUTH": False,
        "AWS_S3_CUSTOM_DOMAIN": None,
    }

    def test_supabase_public_bucket_uses_public_object_url(self):
        with override_settings(**self.BASE_SETTINGS):
            storage = SupabaseS3Storage()
            url = storage.url("posts/2026/12/photo name.webp")

        self.assertEqual(
            url,
            "https://project-ref.supabase.co/storage/v1/object/public/"
            "snapgram-media/posts/2026/12/photo%20name.webp",
        )
        self.assertNotIn("/storage/v1/s3/", url)

    def test_supabase_url_keeps_location_prefix(self):
        settings = {**self.BASE_SETTINGS, "AWS_LOCATION": "uploads"}
        with override_settings(**settings):
            url = SupabaseS3Storage().url("avatars/alice.webp")

        self.assertEqual(
            url,
            "https://project-ref.supabase.co/storage/v1/object/public/"
            "snapgram-media/uploads/avatars/alice.webp",
        )

    def test_other_s3_endpoints_keep_default_storage_behaviour(self):
        settings = {
            **self.BASE_SETTINGS,
            "AWS_S3_ENDPOINT_URL": "https://account.r2.cloudflarestorage.com",
        }
        with override_settings(**settings):
            storage = SupabaseS3Storage()
            with patch(
                "storages.backends.s3.S3Storage.url", return_value="fallback-url"
            ) as parent_url:
                self.assertEqual(storage.url("posts/photo.webp"), "fallback-url")
                parent_url.assert_called_once_with(
                    name="posts/photo.webp",
                    parameters=None,
                    expire=None,
                    http_method=None,
                )

    def test_custom_domain_and_private_bucket_keep_default_behaviour(self):
        custom_domain = {
            **self.BASE_SETTINGS,
            "AWS_S3_CUSTOM_DOMAIN": "cdn.example.com",
        }
        with override_settings(**custom_domain):
            storage = SupabaseS3Storage()
            with patch(
                "storages.backends.s3.S3Storage.url", return_value="custom-url"
            ) as parent_url:
                self.assertEqual(storage.url("posts/photo.webp"), "custom-url")
                parent_url.assert_called_once()

        private = {**self.BASE_SETTINGS, "AWS_QUERYSTRING_AUTH": True}
        with override_settings(**private):
            storage = SupabaseS3Storage()
            with patch(
                "storages.backends.s3.S3Storage.url", return_value="signed-url"
            ) as parent_url:
                self.assertEqual(storage.url("posts/photo.webp"), "signed-url")
                parent_url.assert_called_once()
