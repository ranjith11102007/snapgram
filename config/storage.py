"""Storage helpers for SNAPGRAM production media."""

from urllib.parse import quote, urlencode, urlparse

from storages.backends.s3 import S3Storage
from storages.utils import clean_name

S3_STORAGE_BACKEND = "storages.backends.s3.S3Storage"
SUPABASE_STORAGE_BACKEND = "config.storage.SupabaseS3Storage"


def resolve_storage_backend(backend):
    """Use the Supabase-aware S3 backend whenever generic S3Storage is configured.

    The subclass keeps S3Storage behaviour for Cloudflare R2, Backblaze B2, AWS
    S3 and custom domains, and only changes URL generation for public Supabase
    Storage buckets.
    """
    if backend == S3_STORAGE_BACKEND:
        return SUPABASE_STORAGE_BACKEND
    return backend


class SupabaseS3Storage(S3Storage):
    """S3-compatible storage that serves public Supabase objects correctly.

    Supabase's S3 endpoint is used for uploads, deletes and metadata. Public
    buckets are read through its dedicated public-object URL, not the S3
    endpoint (which returns 403 for unsigned reads).
    """

    def _supabase_public_host(self):
        endpoint = (self.endpoint_url or "").rstrip("/")
        parsed = urlparse(endpoint)
        if parsed.scheme not in ("http", "https"):
            return ""
        host = parsed.hostname or ""
        if not host.endswith(".supabase.co"):
            return ""
        if parsed.path.rstrip("/") != "/storage/v1/s3":
            return ""
        return parsed.netloc

    def url(self, name, parameters=None, expire=None, http_method=None):
        host = self._supabase_public_host()
        if host and not self.custom_domain and not self.querystring_auth:
            normalized = self._normalize_name(clean_name(name))
            public_url = (
                f"{self.url_protocol}//{host}/storage/v1/object/public/"
                f"{quote(self.bucket_name, safe='')}/{quote(normalized, safe='/')}"
            )
            if parameters:
                public_url = f"{public_url}?{urlencode(parameters)}"
            return public_url
        return super().url(
            name=name,
            parameters=parameters,
            expire=expire,
            http_method=http_method,
        )
