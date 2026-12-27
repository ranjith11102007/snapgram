"""Shared video validation helpers.

Videos are stored as uploaded (no server-side transcoding is available on the
free tier). Validation checks the filename extension, declared content type
when present, and the container signature before a file is accepted.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

MAX_VIDEO_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_STORY_CLIP_MS = 60_000
ALLOWED_VIDEO_EXTENSIONS = {".mp4": "mp4", ".webm": "webm"}
GENERIC_CONTENT_TYPES = {"", "application/octet-stream"}
ALLOWED_VIDEO_CONTENT_TYPES = {"video/mp4", "video/webm"} | GENERIC_CONTENT_TYPES


class VideoValidationError(ValueError):
    """Raised when an uploaded video fails content validation."""


def is_video_upload(uploaded_file):
    """Return True when an upload should be handled as a video."""
    if not uploaded_file:
        return False
    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    suffix = Path(getattr(uploaded_file, "name", "") or "").suffix.lower()
    return content_type.startswith("video/") or suffix in ALLOWED_VIDEO_EXTENSIONS


def video_extension(uploaded_file):
    """Return the normalized extension (including the dot) for a video upload."""
    return Path(getattr(uploaded_file, "name", "") or "").suffix.lower()


def video_content_type(uploaded_file):
    """Return the MIME type used when rendering a stored video."""
    ext = video_extension(uploaded_file)
    if ext == ".webm":
        return "video/webm"
    return "video/mp4"


def validate_video_upload(uploaded_file, max_bytes=None):
    """Validate a video upload in place and return its normalized extension.

    Raises VideoValidationError when the upload is missing, too large, has an
    unsupported extension/MIME pairing, or does not look like MP4/WebM.
    """
    if not uploaded_file:
        raise VideoValidationError("A video file is required.")

    limit = MAX_VIDEO_BYTES if max_bytes is None else max_bytes
    if getattr(uploaded_file, "size", 0) > limit:
        raise VideoValidationError(
            f"Video is too large. Maximum size is {limit // (1024 * 1024)} MB."
        )

    ext = video_extension(uploaded_file)
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise VideoValidationError(
            "Unsupported video format. Upload an MP4 or WebM video."
        )

    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    if content_type not in ALLOWED_VIDEO_CONTENT_TYPES:
        raise VideoValidationError("Upload a valid MP4 or WebM video.")
    if (
        content_type == "video/mp4" and ext != ".mp4"
    ) or (
        content_type == "video/webm" and ext != ".webm"
    ):
        raise VideoValidationError(
            "The video file extension does not match its content type."
        )

    try:
        uploaded_file.seek(0)
        header = uploaded_file.read(16)
    except (OSError, ValueError) as exc:
        raise VideoValidationError("Upload a valid MP4 or WebM video.") from exc
    finally:
        try:
            uploaded_file.seek(0)
        except (OSError, ValueError):
            pass

    if ext == ".mp4":
        looks_valid = len(header) >= 12 and header[4:8] == b"ftyp"
    else:
        looks_valid = header.startswith(b"\x1aE\xdf\xa3")

    if not looks_valid:
        raise VideoValidationError(
            "Upload a valid MP4 or WebM video. The file could not be recognized."
        )
    return ext


def delete_video_file(field_file):
    """Safely remove a stored video; a missing file is logged, not fatal."""
    if not field_file:
        return
    try:
        field_file.delete(save=False)
    except Exception:
        logger.exception("Failed to delete video file %s", field_file.name)
