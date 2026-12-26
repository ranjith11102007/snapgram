"""Shared image validation, processing, and cleanup helpers.

Used by both profile avatars and post photos so upload security rules stay
consistent across the application.
"""

import io
import logging
from uuid import uuid4

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_DIMENSION = 6000


class ImageValidationError(ValueError):
    """Raised when an uploaded image fails content validation."""


def validate_image_size(uploaded_file, max_bytes=MAX_IMAGE_BYTES):
    """Reject oversized uploads before Pillow decodes them."""
    if uploaded_file and uploaded_file.size > max_bytes:
        raise ImageValidationError("Image is too large. Maximum size is 5 MB.")


def process_image(uploaded_file, *, max_side=None, square_size=None, quality=85):
    """Validate decoded content and return a clean WebP ContentFile.

    Format is checked from decoded content, not the filename or MIME header.
    EXIF metadata is stripped by re-encoding, and transparent pixels are
    composited onto white before conversion.
    """
    if not uploaded_file:
        raise ImageValidationError("An image is required.")
    validate_image_size(uploaded_file)

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as probe:
            probe.verify()

        uploaded_file.seek(0)
        with Image.open(uploaded_file) as image:
            if image.format not in ALLOWED_IMAGE_FORMATS:
                raise ImageValidationError(
                    "Unsupported image format. Upload a JPEG, PNG, or WebP image."
                )
            width, height = image.size
            if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                raise ImageValidationError("Image dimensions are too large.")

            image.load()
            image = ImageOps.exif_transpose(image)

            if image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            ):
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")

            if square_size:
                result = ImageOps.fit(
                    image, square_size, method=Image.Resampling.LANCZOS
                )
            elif max_side and max(image.size) > max_side:
                result = image.copy()
                result.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            else:
                result = image.copy()

            output = io.BytesIO()
            result.save(output, format="WEBP", quality=quality)
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageValidationError(
            "Upload a valid JPEG, PNG, or WebP image."
        ) from exc
    finally:
        uploaded_file.seek(0)

    return ContentFile(output.getvalue(), name=f"{uuid4().hex}.webp")


def delete_image_file(field_file):
    """Safely remove a stored image; a missing file is logged, not fatal."""
    if not field_file:
        return
    try:
        field_file.delete(save=False)
    except Exception:
        logger.exception("Failed to delete image file %s", field_file.name)
